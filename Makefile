#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: Makefile
# @description: Top-level GNU Make entrypoints for unit testing, end-to-end verification, sister-repo syncing, Ordnancefile profile validation, Debian package compilation, and ISO/Pi image builds.
# @andMore: Preserves strict POSIX/GNU Make tab indentation on all recipe lines. Invoked locally by operators and by GitHub Actions CI/CD workflows (build-packages.yml, build-ubuntu-iso.yml, build-pi-image.yml, release-spins.yml). Licensed under GNU GPLv3.
#==========================================

# @brief Force bash shell for pipefail/subshell reliability and allow caller override of Python interpreter.
SHELL := /bin/bash
PYTHON ?= python3

.PHONY: help test verify sync-ecosystem validate-profiles deb-packages build-gnome build-mate build-pi iso-gnome iso-mate img-pi5 clean

# @brief Print available OrdnanceOS developer, verification, packaging, and image build targets.
help:
	@echo "OrdnanceOS Build & Verification Targets"
	@echo "  make test              - Run Python unit tests across all packages & clients"
	@echo "  make verify            - Run end-to-end verification suite (tests/verify_all.sh)"
	@echo "  make sync-ecosystem    - Fetch/update pinned sister repos (OrdnanceMesh/Comms/Doctrine/KiloCW) into vendor/"
	@echo "  make validate-profiles - Validate all starter Ordnancefiles in profiles/"
	@echo "  make deb-packages      - Build all .deb packages in packages/ (Debian/Ubuntu host)"
	@echo "  make iso-gnome         - Build OrdnanceOS GNOME x86_64 live ISO (alias: build-gnome)"
	@echo "  make iso-mate          - Build OrdnanceOS MATE x86_64 live ISO (alias: build-mate)"
	@echo "  make img-pi5           - Build OrdnanceOS Pi 5 ARM64 image via pi-gen (alias: build-pi)"
	@echo "  make clean             - Remove build artifacts"

# @brief Run Python unittest suites across ordnance-cli, ordnance-packs, ordnance-control-center, and OrdnanceMesh bridge.
test:
	PYTHONPATH=packages/ordnance-cli:packages/ordnance-packs:packages/ordnance-control-center \
		$(PYTHON) -m unittest discover -s packages/ordnance-cli/tests -v
	PYTHONPATH=packages/ordnance-cli:packages/ordnance-packs:packages/ordnance-control-center \
		$(PYTHON) -m unittest discover -s packages/ordnance-packs/tests -v
	PYTHONPATH=packages/ordnance-cli:packages/ordnance-packs:packages/ordnance-control-center \
		$(PYTHON) -m unittest discover -s packages/ordnance-control-center/tests -v
	PYTHONPATH=clients/ordnancemesh/bridge \
		$(PYTHON) -m unittest discover -s clients/ordnancemesh/bridge -p "test_*.py" -v

# @brief Run full 8-check end-to-end verification suite (C++20, ZeroMQ UDS, EMCON, Kiwix ZIM, panic dry-run, Python, branding, site).
verify:
	./tests/verify_all.sh

# @brief Clone or update pinned upstream sister repositories (OrdnanceMesh, OrdnanceComms, OrdnanceDoctrine, KiloCW) into vendor/.
sync-ecosystem:
	./scripts/sync-ecosystem.sh

# @brief Dry-run validate all declarative starter profiles in profiles/*.Ordnancefile via ordnance-apply.
validate-profiles:
	@for f in profiles/*.Ordnancefile; do \
		echo "Validating $$f..."; \
		PYTHONPATH=packages/ordnance-cli $(PYTHON) packages/ordnance-cli/bin/ordnance-apply --dry-run --no-restart "$$f" || exit 1; \
	done

# @brief Build all seven OrdnanceOS binary .deb packages via dpkg-buildpackage into dist/debs/.
# @note Requires Debian/Ubuntu packaging toolchain (debhelper, dh-python, libzmq3-dev, nlohmann-json3-dev).
deb-packages:
	@mkdir -p dist/debs
	@for pkg in ordnance-core ordnance-cli ordnance-packs ordnance-doctrine ordnance-security ordnance-control-center ordnance-comms-meta; do \
		echo "==> Building $$pkg"; \
		(cd "packages/$$pkg" && dpkg-buildpackage -us -uc -b) && \
		mv packages/$${pkg}_*.deb dist/debs/; \
	done

# @brief Build OrdnanceOS Ubuntu 24.04 LTS GNOME x86_64 iso-hybrid live image.
build-gnome iso-gnome:
	./builders/ubuntu/build-spin.sh gnome

# @brief Build OrdnanceOS Ubuntu 24.04 LTS MATE x86_64 iso-hybrid live image.
build-mate iso-mate:
	./builders/ubuntu/build-spin.sh mate

# @brief Cross-build OrdnanceOS Raspberry Pi 5 ARM64 (.img.xz) image via pi-gen Docker runner.
build-pi img-pi5:
	./builders/pi/build-pi-image.sh

# @brief Remove generated dist artifacts, live-build/pi-gen work directories, and temporary Debian build files.
clean:
	rm -rf dist/ builders/ubuntu/work/ builders/pi/work/
	find packages -name "*.deb" -o -name "*.buildinfo" -o -name "*.changes" | xargs -r rm -f
