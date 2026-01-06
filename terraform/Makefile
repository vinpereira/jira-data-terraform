# Makefile to create Lambda layers
.PHONY: help layers pyyaml requests clean

# Configuration
PYTHON := python3
ROOT_DIR := $(dir $(abspath $(lastword $(MAKEFILE_LIST))))

help: ## Show help
	@echo "Commands available"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' ${MAKEFILE_LIST} | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-20s\033[0m %s\n", $$1, $$2}'

layers: pyyaml requests ## Create all layers

pyyaml: ## Create PyYAML layer
	@echo "Creating PyYAML layer..."
	@cd $(ROOT_DIR) && $(PYTHON) build_pyyaml_layer.py

requests: ## Create Requests layer
	@echo "Creating Requests layer..."
	@cd $(ROOT_DIR) && $(PYTHON) build_requests_layer.py

clean: ## Clean generated layer files
	@echo "Cleaning Lambda layers..."
	@rm -rf $(ROOT_DIR)lambda_layers/*.zip
	@echo "✅ Layers cleaned"