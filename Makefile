.PHONY: install lint test sandbox-image validate build deploy-staging bot serve

install:
	pip install -e ".[dev,sandbox,apk,guard]"
	python -m playwright install chromium

lint:
	ruff check .
	ruff format --check .
	mypy

test:
	pytest -q

sandbox-image:
	docker build -f sandbox/Dockerfile -t redflagged-sandbox .

validate:
	cfn-lint infra/template.yaml
	sam validate --lint --template infra/template.yaml --region ap-south-1

build: validate
	sam build --template infra/template.yaml

deploy-staging: build
	sam deploy --guided --stack-name redflagged-staging --capabilities CAPABILITY_IAM

bot:
	redflagged bot

serve:
	redflagged serve
