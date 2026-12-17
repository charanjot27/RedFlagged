from models.muril.dedup_split import canonical, group_near_duplicates, split_groups


def test_canonical_masks_numbers_and_links():
    assert canonical("Pay Rs 500 at https://a.example/x NOW") == canonical(
        "pay rs 900 at http://b.example now"
    )


def test_near_duplicates_share_a_group_and_a_split():
    base = "Your SBI account will be blocked today, update KYC at {} and call {}"
    texts = [base.format(f"http://kyc{i}.example", f"98765{i:05d}") for i in range(5)]
    texts += [f"Completely different message number {w} about lunch plans" for w in ("one", "two", "three")]
    texts += [f"unrelated text {i} " + " ".join(f"word{i}{j}" for j in range(8)) for i in range(30)]
    groups = group_near_duplicates(texts)
    assert len({groups[i] for i in range(5)}) == 1
    splits = split_groups(texts)
    assert len({splits[i] for i in range(5)}) == 1
    assert set(splits) <= {"train", "validation", "test"}


def test_split_is_deterministic():
    texts = [f"message {i} " + "x" * i for i in range(40)]
    assert split_groups(texts) == split_groups(texts)
