.PHONY: install lint test sandbox-image validate build deploy deploy-dry-run smoke api-docs bot serve

install:
	pip install -e ".[dev,sandbox,apk,guard]"
	python -m playwright install chromium

lint:
	shellcheck scripts/*.sh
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

deploy:
	bash scripts/deploy.sh

deploy-dry-run:
	bash scripts/deploy.sh --dry-run

smoke:
	python scripts/smoke_test.py --api $(API)

api-docs:
	python scripts/build_api_docs.py

bot:
	redflagged bot

serve:
	redflagged serve
