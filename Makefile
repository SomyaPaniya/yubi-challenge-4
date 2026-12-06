.PHONY: build run test bench

build:
	docker build -t yubi4 .

run: build
	docker run --rm yubi4

test:
	python -m pytest

bench:
	python -c "import sys; sys.path.insert(0, 'src'); from auditor.bench import main; main()"
