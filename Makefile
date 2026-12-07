SHELL := /bin/bash
PYTHON ?= python3

.PHONY: help test verify sync-ecosystem validate-profiles deb-packages build-gnome build-mate build-pi clean

help:
	@echo "OrdnanceOS Build & Verification Targets"
	@echo "  make test              - Run Python unit tests across all packages & clients"
	@echo "  make verify            - Run end-to-end verification suite (tests/verify_all.sh)"
	@echo "  make sync-ecosystem    - Fetch/update pinned sister repos (OrdnanceMesh/Comms/Doctrine/KiloCW) into vendor/"
	@echo "  make validate-profiles - Validate all starter Ordnancefiles in profiles/"
	@echo "  make deb-packages      - Build all .deb packages in packages/ (Debian/Ubuntu host)"
	@echo "  make build-gnome       - Build OrdnanceOS GNOME x86_64 live ISO"
	@echo "  make build-mate        - Build OrdnanceOS MATE x86_64 live ISO"
	@echo "  make build-pi          - Build OrdnanceOS Pi ARM64 image via pi-gen"
	@echo "  make clean             - Remove build artifacts"

test:
	PYTHONPATH=packages/ordnance-cli:packages/ordnance-packs:packages/ordnance-control-center \
		$(PYTHON) -m unittest discover -s packages/ordnance-cli/tests -v
	PYTHONPATH=packages/ordnance-cli:packages/ordnance-packs:packages/ordnance-control-center \
		$(PYTHON) -m unittest discover -s packages/ordnance-packs/tests -v
	PYTHONPATH=packages/ordnance-cli:packages/ordnance-packs:packages/ordnance-control-center \
		$(PYTHON) -m unittest discover -s packages/ordnance-control-center/tests -v
	PYTHONPATH=clients/ordnancemesh/bridge \
		$(PYTHON) -m unittest discover -s clients/ordnancemesh/bridge -p "test_*.py" -v

verify:
	./tests/verify_all.sh

sync-ecosystem:
	./scripts/sync-ecosystem.sh

validate-profiles:
	@for f in profiles/*.Ordnancefile; do \
		echo "Validating $$f..."; \
		PYTHONPATH=packages/ordnance-cli $(PYTHON) packages/ordnance-cli/bin/ordnance-apply --dry-run --no-restart "$$f" || exit 1; \
	done

deb-packages:
	@mkdir -p dist/debs
	@for pkg in ordnance-core ordnance-cli ordnance-packs ordnance-doctrine ordnance-security ordnance-control-center ordnance-comms-meta; do \
		echo "==> Building $$pkg"; \
		(cd "packages/$$pkg" && dpkg-buildpackage -us -uc -b) && \
		mv packages/$${pkg}_*.deb dist/debs/; \
	done

build-gnome:
	./builders/ubuntu/build-spin.sh gnome

build-mate:
	./builders/ubuntu/build-spin.sh mate

build-pi:
	./builders/pi/build-pi-image.sh

clean:
	rm -rf dist/ builders/ubuntu/work/ builders/pi/work/
	find packages -name "*.deb" -o -name "*.buildinfo" -o -name "*.changes" | xargs -r rm -f
