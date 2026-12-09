# Local / EC2 deploy helpers — no secrets; expects .env on the host.
PYTHON ?= .venv/bin/python
PIP ?= .venv/bin/pip

.PHONY: install migrate collectstatic check deploy-release

install:
	$(PIP) install -r requirements.txt

migrate:
	$(PYTHON) manage.py migrate --noinput

collectstatic:
	$(PYTHON) manage.py collectstatic --noinput

check:
	$(PYTHON) manage.py check

deploy-release: install migrate collectstatic
