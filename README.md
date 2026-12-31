# tiny-eda

> A small chip design platform: Bazel rules for open-source EDA tools, a Slurm cluster set up with Ansible, and Python tools that run regressions and layouts on it.

- Last update: 2026-12-31
- Status: All phases are done. It runs on one computer in Docker.

---

## Summary

- The test design is [PicoRV32](https://github.com/YosysHQ/picorv32), an open-source RISC-V CPU, on the open SkyWater 130 nm process.
- Bazel rules run Verilator, Yosys and OpenROAD, from Verilog to a routed layout with timing and area reports.
- One nixpkgs commit pins all tools for ARM64 and x86-64.
- Ansible makes a Slurm cluster with 1 controller and 3 compute nodes. The nodes are containers with systemd.
- `tinyeda regress` runs random RISC-V programs on the cluster and compares the CPU with a Python reference model.
- Prometheus and Grafana show the queue, CPU, memory and node failures. The CPU numbers helped to find a scheduler delay. The fix made a regression with 1,200 tasks 2.7 times faster.

## Phases

| Phase | Name           | Done when                                                        |
| ----- | -------------- | ---------------------------------------------------------------- |
| 0     | Simulation     | `bazel test` builds the CPU with Verilator and passes            |
| 1     | Layout         | One command gives a routed layout with area and timing reports   |
| 2     | Reproducible   | Tools are pinned, and two builds give the same output hashes     |
| 3     | Cluster        | Ansible makes the Slurm cluster, and a second run changes nothing |
| 4     | Regression     | One command runs a regression and gives one report               |
| 5     | Monitoring     | A dashboard, alerts, and one bottleneck found and fixed          |
| 6     | Write-up       | Results in this README                                           |

## Results

All numbers come from an Apple M5 Pro Mac with Docker Desktop. Each compute node has 4 CPUs and 3 GB.

### Layout

| Block                | Clock | Cell area   | Setup slack | Hold slack | Route violations | Antenna violations | Build time |
| -------------------- | ----- | ----------- | ----------- | ---------- | ---------------- | ------------------ | ---------- |
| Full CPU, RV32IM     | 12 ns | 111,747 µm² | +0.337 ns   | +0.404 ns  | 0                | 0                  | 208 s      |
| Divider only         | 12 ns | 11,680 µm²  | +3.091 ns   | +0.465 ns  | 0                | 0                  | 22 s       |

- Two nodes built the full CPU, each without a cached result. The SHA-256 hashes of all 5 output files are the same.
- The build takes 208 seconds without the cache, and 1.6 seconds with the cache.
- OpenROAD does not route again after it adds antenna diodes. The flow routes again until no violation is left.
- The final wires are slower than the estimate before the route. The timing repair keeps a margin of 0.5 ns for this.

### Verification

- 600 random programs pass in 2 seconds or less with 12 tasks. A run of 12,000 programs passes in 17.7 seconds. Both cover all 53 coverage points.
- The tests add 4 known bugs to the CPU. The regression finds each one and prints the command that repeats the failure.

### Bottleneck

A regression with 1,200 programs on 12 CPUs, before and after the fix:

| Slurm tasks | Before  | After   |
| ----------- | ------- | ------- |
| 1,200       | 267.9 s | 100.0 s |
| 120         | 26.5 s  | 9.7 s   |
| 48          | 10.7 s  | 4.1 s   |
| 12          | 2.5 s   | 3.0 s   |

- The CPUs were only 3% busy while tasks waited in the queue.
- Slurm waited 3 seconds between groups of batch jobs. This is the default of `batch_sched_delay`. The cluster now uses 0.
- Each task also has a fixed start cost, so `tinyeda` puts many programs in one task. The default is 12 tasks.

### Failure drills

- Node failure: the drill stopped 1 of 3 nodes during a regression with 24,000 programs. The `NodeDown` alert came 75 seconds later. Slurm started the 4 lost tasks again, and all programs passed in 216 seconds.
- Controller failure: the Slurm controller was down for 27 seconds during the same regression. The `TargetDown` alert came, and all programs passed in 61 seconds.
- Memory limit: a job used 300 MB with a limit of 100 MB. The kernel stopped only this job, and the `JobOutOfMemory` alert came 2 seconds later.

The dashboard shows the node drill. Slurm waits about 2 minutes before it starts lost tasks again.

![Grafana dashboard during the node drill](docs/img/dashboard.png)

## Requirements

- Docker with 12 GB of memory, and `make`. The tools are in the image.
- 4 CPUs. With fewer, set `NODE_CPUS`, for example `NODE_CPUS=2 make up`.
- The first image build downloads the tools and needs 6 GB of disk space.

## Setup

```bash
make up        # Build the image, start the containers and set up the cluster
make test      # Bazel tests: reference model, random programs, known bugs
make regress   # 600 random programs on the cluster
make flow      # Routed layout of the full CPU
make drill-node  # Stop a node during a regression
make down      # Stop the containers and keep the data
make clean     # Also delete the cache, results and metrics
```

Grafana is at http://localhost:3000, Prometheus at http://localhost:9090.

## Layout of the repo

| Path               | Content                                                             |
| ------------------ | ------------------------------------------------------------------- |
| `rules/`           | Bazel rules for simulation, synthesis, and place and route          |
| `flow/`            | Yosys and OpenROAD scripts                                          |
| `designs/`         | PicoRV32 targets and the known bugs                                 |
| `verif/`           | Program generator, reference model and C++ testbench                |
| `tinyeda/`         | Command line tool for Slurm jobs and reports                        |
| `ansible/`         | Playbook for the Slurm cluster                                      |
| `monitoring/`      | Slurm and node exporter, alerts and dashboard                       |
| `docker/`          | Pinned toolchain and node image                                     |

## Limits

- It uses open-source tools and an open process. It does not use commercial EDA tools.
- All nodes are containers on one computer. There is no real network or shared storage between them.
- The checks are simulation, routing, antenna and timing at one corner. There is no gate-level simulation, DRC or LVS sign-off.
- The containers are privileged, because systemd and Slurm need cgroups. Use them on a local computer only.

## Licence

MIT. PicoRV32, OpenROAD, Yosys, Verilator and the SkyWater files keep their own licences.
