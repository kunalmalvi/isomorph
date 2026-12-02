# Convenience targets. Everything also works without make: see README.md.
PY ?= python3

.PHONY: run test doctor backup docker bench check
run:
	$(PY) ./isomorph serve

test:
	cd backend && $(PY) -m pytest tests -q -rs

doctor:
	$(PY) ./isomorph doctor

backup:
	$(PY) ./isomorph backup

docker:
	docker compose -f docker-compose.simple.yml up --build

bench:
	$(PY) scripts/bench_all.py --check

check:
	$(PY) -m compileall -q backend scripts
	$(PY) scripts/validate_seed_data.py
	$(PY) scripts/bench_all.py --check
