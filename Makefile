# Thin entrypoint — includes the generated agent launcher.
#
# All agent commands (agent-run / agent-native / agent-build / agent-install /
# agent-check / ...) come from the generated .agents/agents.mk. Run `make help`
# to list them. Add your own repo-specific (non-agent) targets below the include.
include .agents/agents.mk

.PHONY: check lint test sweep golden golden-update delete-vcmi-maps build release
check:
	$(MAKE) --no-print-directory -j2 -O lint test

lint:
	uv run ruff check vcmi_mapgen
	uv run ruff format --check vcmi_mapgen
	uv run basedpyright
	uv run lint-imports

test:
	uv run python -m pytest -q -n auto --dist worksteal

sweep:
	uv run python -m pytest -q -n auto -m slow

golden:
	uv run python -m pytest -q -n 2 -m golden vcmi_mapgen/golden_test.py

golden-update:
	GOLDEN_UPDATE=1 uv run python -m pytest -q -p no:xdist -m golden vcmi_mapgen/golden_test.py

build:
	rm -rf dist && uv build --out-dir dist

release:
	gh workflow run release.yml --ref main
	@echo "dispatched. The release PR appears in ~30s; find it with:"
	@echo "  gh pr list --label 'autorelease: pending'"

delete-vcmi-maps:
	rm -rf ~/.var/app/eu.vcmi.VCMI/data/vcmi/Maps/VcmiMapsGen/* && rm -rf ./out/*

build-6-player-allies-H:
	uv run python ./scripts/gen_batch.py --dest vcmi --players 6 --team 0,0,1,1,2,2 --size H --count 4

build-4-player-allies-S:
	uv run python ./scripts/gen_batch.py --dest vcmi --players 4 --team 0,0,1,1 --size S --count 4

build-4v4-xl:
	uv run python ./scripts/gen_batch.py --dest vcmi --players 4 --size XL --count 4

build-4v4-small:
	uv run python ./scripts/gen_batch.py --dest vcmi --players 4 --size S --count 4
