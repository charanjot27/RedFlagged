"""Amazon AI adapters against botocore's Stubber: the exact requests we send, and how replies map."""

import io

import boto3
import pytest
from botocore.stub import Stubber
from PIL import Image

from redflagged.adapters.aws_comprehend import ComprehendLanguageDetector, ComprehendPersonalData
from redflagged.adapters.aws_guardduty import S3MalwareScanStatus
from redflagged.adapters.aws_images import fit_image
from redflagged.adapters.aws_rekognition import RekognitionFaces
from redflagged.adapters.aws_textract import TextractReader
from redflagged.adapters.aws_translate import AwsTranslator
from redflagged.adapters.bedrock import BedrockExplainer
from redflagged.application.ports import FamousFace, PersonalData, TransientError


def client(name):
    return boto3.client(name, region_name="ap-south-1", aws_access_key_id="x", aws_secret_access_key="x")


def png(size=(40, 30)):
    out = io.BytesIO()
    Image.new("RGB", size, "white").save(out, format="PNG")
    return out.getvalue()


def test_fit_image_keeps_small_png_and_shrinks_big_or_odd_pictures():
    small = png()
    assert fit_image(small, 10_000_000, 10_000) is small
    out = io.BytesIO()
    Image.new("RGB", (3000, 2000), "red").save(out, format="BMP")
    fitted = fit_image(out.getvalue(), 200_000, 1000)
    with Image.open(io.BytesIO(fitted)) as picture:
        assert picture.format == "JPEG" and max(picture.size) <= 1000
    assert len(fitted) <= 200_000


def test_textract_joins_lines_only():
    textract = client("textract")
    image = png()
    with Stubber(textract) as stub:
        stub.add_response(
            "detect_document_text",
            {
                "Blocks": [
                    {"BlockType": "PAGE"},
                    {"BlockType": "LINE", "Text": "Your SBI KYC is pending."},
                    {"BlockType": "WORD", "Text": "Your"},
                    {"BlockType": "LINE", "Text": "Update: sbi-kyc.example/login"},
                ]
            },
            {"Document": {"Bytes": image}},
        )
        assert (
            TextractReader(textract).read(image) == "Your SBI KYC is pending.\nUpdate: sbi-kyc.example/login"
        )


def test_textract_throttling_is_temporary():
    textract = client("textract")
    with Stubber(textract) as stub:
        stub.add_client_error("detect_document_text", "ThrottlingException")
        with pytest.raises(TransientError):
            TextractReader(textract).read(png())


def test_comprehend_language_needs_a_confident_answer():
    comprehend = client("comprehend")
    with Stubber(comprehend) as stub:
        stub.add_response(
            "detect_dominant_language",
            {"Languages": [{"LanguageCode": "hi", "Score": 0.93}, {"LanguageCode": "en", "Score": 0.05}]},
            {"Text": "aapka khata band"},
        )
        stub.add_response("detect_dominant_language", {"Languages": [{"LanguageCode": "en", "Score": 0.4}]})
        detector = ComprehendLanguageDetector(comprehend)
        assert detector.detect("aapka khata band") == "hi"
        assert detector.detect("ok") is None
    assert detector.detect("   ") is None  # never calls the service for nothing


def test_comprehend_pii_maps_types_and_drops_unsure_or_unknown_ones():
    comprehend = client("comprehend")
    text = "Rahul, card 4111 1111 1111 1111 CVV 123"
    with Stubber(comprehend) as stub:
        stub.add_response(
            "detect_pii_entities",
            {
                "Entities": [
                    {"Type": "NAME", "Score": 0.99, "BeginOffset": 0, "EndOffset": 5},
                    {"Type": "CREDIT_DEBIT_NUMBER", "Score": 0.98, "BeginOffset": 12, "EndOffset": 31},
                    {"Type": "CREDIT_DEBIT_CVV", "Score": 0.5, "BeginOffset": 36, "EndOffset": 39},
                    {"Type": "URL", "Score": 0.99, "BeginOffset": 0, "EndOffset": 1},
                ]
            },
            {"Text": text, "LanguageCode": "en"},
        )
        found = ComprehendPersonalData(comprehend).find(text)
    assert found == [PersonalData("name", 0, 5), PersonalData("card", 12, 31)]


def test_translate_caches_and_skips_unsupported_languages():
    translate = client("translate")
    with Stubber(translate) as stub:
        stub.add_response(
            "translate_text",
            {
                "TranslatedText": "संदेश आपका OTP माँगता है",
                "SourceLanguageCode": "en",
                "TargetLanguageCode": "hi",
            },
            {"Text": "The message asks for your OTP", "SourceLanguageCode": "en", "TargetLanguageCode": "hi"},
        )
        translator = AwsTranslator(translate)
        first = translator.translate("The message asks for your OTP", "hi")
        assert translator.translate("The message asks for your OTP", "hi") == first  # from the cache
    assert first == "संदेश आपका OTP माँगता है"
    assert translator.translate("anything", "hinglish") == "anything"  # no call for other languages


def test_rekognition_returns_named_faces():
    rekognition = client("rekognition")
    image = png()
    with Stubber(rekognition) as stub:
        stub.add_response(
            "recognize_celebrities",
            {
                "CelebrityFaces": [{"Name": "Famous Person", "MatchConfidence": 99.2}],
                "UnrecognizedFaces": [],
            },
            {"Image": {"Bytes": image}},
        )
        assert RekognitionFaces(rekognition).famous_faces(image) == [FamousFace("Famous Person", 99.2)]


def test_guardduty_tag_is_read_and_missing_object_means_not_yet():
    s3 = client("s3")
    with Stubber(s3) as stub:
        stub.add_response(
            "get_object_tagging",
            {"TagSet": [{"Key": "GuardDutyMalwareScanStatus", "Value": "THREATS_FOUND"}]},
            {"Bucket": "incoming-bucket", "Key": "incoming/a.apk"},
        )
        stub.add_response("get_object_tagging", {"TagSet": []})
        stub.add_client_error("get_object_tagging", "NoSuchKey")
        scanner = S3MalwareScanStatus(s3, "incoming-bucket")
        assert scanner.status("incoming/a.apk") == "THREATS_FOUND"
        assert scanner.status("incoming/b.apk") is None
        assert scanner.status("incoming/c.apk") is None


def _converse(text, stop="end_turn"):
    return {
        "output": {"message": {"role": "assistant", "content": [{"text": text}]}},
        "stopReason": stop,
        "usage": {"inputTokens": 1, "outputTokens": 1, "totalTokens": 2},
        "metrics": {"latencyMs": 1},
    }


def test_bedrock_guardrail_is_sent_and_an_intervention_gives_no_text():
    bedrock = client("bedrock-runtime")
    with Stubber(bedrock) as stub:
        stub.add_response("converse", _converse("Sorry, blocked.", stop="guardrail_intervened"))
        stub.add_response("converse", _converse("The message asks for your OTP."))
        explainer = BedrockExplainer(bedrock, "apac.amazon.nova-lite-v1:0", "gr-123", "1")
        assert explainer.explain("NOT_SURE", ["asks for OTP"], "en", "text") == ""
        assert (
            explainer.explain("NOT_SURE", ["asks for OTP"], "en", "text") == "The message asks for your OTP."
        )


def test_bedrock_without_guardrail_sends_no_guardrail_config():
    bedrock = client("bedrock-runtime")
    sent = {}
    bedrock.meta.events.register(
        "provide-client-params.bedrock-runtime.Converse", lambda params, **_: sent.update(params)
    )
    with Stubber(bedrock) as stub:
        stub.add_response("converse", _converse("ok"))
        BedrockExplainer(bedrock, "amazon.nova-lite-v1:0").explain("NOT_SURE", ["x"], "en", "text")
    assert "guardrailConfig" not in sent
