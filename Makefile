.PHONY: api web test collector test-ml
api:
	python3 scripts/start_api.py
web:
	cd apps/web && npm run dev
collector:
	PYTHONPATH=apps/collector .venv/bin/python -m mosaic_collector.collector
test-ml:
	PYTHONPATH=ml:apps/collector .venv/bin/python -m pytest -q ml/tests apps/collector/tests
test:
	cd apps/api && ../../.venv/bin/python -m pytest -q
	PYTHONPATH=ml:apps/collector .venv/bin/python -m pytest -q ml/tests apps/collector/tests
	cd apps/web && npm run build
