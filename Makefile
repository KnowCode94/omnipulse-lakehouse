.PHONY: run incremental test sql dashboard gdpr lint clean

PYTHON ?= python
PYTHONPATH := src

run:
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) -m omnipulse.pipeline run

incremental:
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) -m omnipulse.pipeline incremental

test:
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) -m pytest -v

sql:
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) scripts/export_sample_queries.py

dashboard:
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) -m omnipulse.pipeline dashboard

gdpr:
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) -m omnipulse.pipeline gdpr-forget --customer-id CUST-00010 --reason "DSAR-DEMO"

lint:
	ruff check src tests

clean:
	rm -rf data warehouse/*.db warehouse/*.duckdb logs .pytest_cache
