.PHONY: image test up down clean cluster status regress flow unit shell drill-node

SHELL := /bin/bash
SEEDS ?= 600
TARGET ?= //designs/picorv32:pnr
# With a terminal, Ctrl-C reaches the command in the container and cancels its jobs
NO_TTY := $(shell [ -t 0 ] || echo -T)
ADMIN := docker compose exec $(NO_TTY) -u eda -w /workspace admin

image:
	docker build -t tiny-eda:dev -f docker/Dockerfile .

# Offline tests of the command line tool and the exporter
unit:
	python3 -m unittest discover -s tests -v

# Starts the containers, then Ansible makes them a Slurm cluster
up: image
	docker compose up -d
	$(MAKE) cluster

cluster:
	docker compose exec -T -e ANSIBLE_CONFIG=/workspace/ansible/ansible.cfg admin ansible-playbook /workspace/ansible/site.yaml

status:
	$(ADMIN) sinfo --Node --long
	$(ADMIN) squeue

test:
	$(ADMIN) bazel test --config=cluster //verif/...

regress:
	$(ADMIN) python3 -m tinyeda regress --seeds $(SEEDS)

flow:
	$(ADMIN) python3 -m tinyeda flow $(TARGET)

# Kills a node during a regression
drill-node:
	scripts/drill-node.sh

shell:
	docker compose exec -u eda -w /workspace admin bash

down:
	docker compose down

# Also deletes the cache, the results and the metrics
clean:
	docker compose down --volumes
