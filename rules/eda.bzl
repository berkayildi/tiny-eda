"""Rules for simulation, synthesis, and place and route."""

_PATH = "/opt/eda/bin"

_TOOLS = {
    "_tools": attr.label(default = "@eda_tools//:versions.txt", allow_single_file = True),
}

NetlistInfo = provider(
    doc = "A gate-level netlist.",
    fields = {"netlist": "Verilog file", "top": "Name of the top module"},
)

def _run(ctx, mnemonic, inputs, outputs, command, env = {}, cpus = None):
    ctx.actions.run_shell(
        mnemonic = mnemonic,
        progress_message = mnemonic + " %{label}",
        inputs = depset(inputs + [ctx.file._tools]),
        outputs = outputs,
        command = "set -euo pipefail\n" + command,
        env = dict(env, PATH = _PATH, LC_ALL = "C.UTF-8"),
        resource_set = cpus,
    )

def _four_cpus(_os, _inputs):
    return {"cpu": 4, "memory": 1500}

def _paths(files):
    return " ".join([f.path for f in files])

def _patched_verilog_impl(ctx):
    out = ctx.actions.declare_file(ctx.label.name + ".v")
    _run(
        ctx,
        "PatchVerilog",
        [ctx.file.src],
        [out],
        """
        count=$(grep -cF -- "$OLD" {src}) || true
        [ "$count" = 1 ] || {{ echo "expected 1 match for: $OLD, found $count" >&2; exit 1; }}
        python3 -c 'import os,sys; sys.stdout.write(open(sys.argv[1]).read().replace(os.environ["OLD"], os.environ["NEW"]))' {src} > {out}
        """.format(src = ctx.file.src.path, out = out.path),
        env = {"OLD": ctx.attr.old, "NEW": ctx.attr.new},
    )
    return [DefaultInfo(files = depset([out]))]

patched_verilog = rule(
    implementation = _patched_verilog_impl,
    doc = "Replaces exactly one line part of a Verilog file. Used to add a known bug.",
    attrs = dict(
        _TOOLS,
        src = attr.label(mandatory = True, allow_single_file = [".v"]),
        old = attr.string(mandatory = True),
        new = attr.string(mandatory = True),
    ),
)

def _verilator_binary_impl(ctx):
    exe = ctx.actions.declare_file(ctx.label.name)
    _run(
        ctx,
        "Verilate",
        ctx.files.srcs + [ctx.file.testbench],
        [exe],
        """
        work=$(mktemp -d)
        trap 'rm -rf "$work"' EXIT
        verilator --cc --exe --build --build-jobs 4 -O3 -Wno-fatal -Wno-lint -Wno-style \\
            --top-module {top} --Mdir "$work" -o sim \\
            -CFLAGS "-O2 -std=c++20 -ffile-prefix-map=$work=." \\
            {srcs} "$PWD/{tb}" > "$work/log" 2>&1 || {{ cat "$work/log"; exit 1; }}
        cp "$work/sim" {out}
        """.format(
            top = ctx.attr.top,
            srcs = _paths(ctx.files.srcs),
            tb = ctx.file.testbench.path,
            out = exe.path,
        ),
        cpus = _four_cpus,
    )
    return [DefaultInfo(files = depset([exe]), executable = exe)]

verilator_binary = rule(
    implementation = _verilator_binary_impl,
    doc = "Compiles Verilog and a C++ testbench to a simulator.",
    executable = True,
    attrs = dict(
        _TOOLS,
        srcs = attr.label_list(mandatory = True, allow_files = [".v"]),
        testbench = attr.label(mandatory = True, allow_single_file = [".cpp"]),
        top = attr.string(mandatory = True),
    ),
)

def _tool_test_impl(ctx):
    script = ctx.actions.declare_file(ctx.label.name)
    args = [ctx.expand_location(a, ctx.attr.data) for a in ctx.attr.args_list]
    ctx.actions.write(script, "#!/opt/eda/bin/bash\nexport PATH={}\nexport PYTHONDONTWRITEBYTECODE=1\nexec python3 {} {}\n".format(
        _PATH,
        ctx.file.main.short_path,
        " ".join(["'%s'" % a for a in args]),
    ), is_executable = True)
    return [DefaultInfo(
        executable = script,
        runfiles = ctx.runfiles(files = [ctx.file.main, ctx.file._tools] + ctx.files.data),
    )]

python_tool_test = rule(
    implementation = _tool_test_impl,
    doc = "Runs a Python script with the pinned interpreter. Exit code 0 is a pass.",
    test = True,
    attrs = dict(
        _TOOLS,
        main = attr.label(mandatory = True, allow_single_file = [".py"]),
        data = attr.label_list(allow_files = True),
        args_list = attr.string_list(),
    ),
)

def _yosys_synth_impl(ctx):
    netlist = ctx.actions.declare_file(ctx.label.name + ".v")
    stats = ctx.actions.declare_file(ctx.label.name + "_stats.json")
    log = ctx.actions.declare_file(ctx.label.name + ".log")
    _run(
        ctx,
        "Synthesise",
        ctx.files.srcs + [ctx.file._script, ctx.file._lib],
        [netlist, stats, log],
        "yosys -Q -T -c {script} > {log} 2>&1 || {{ tail -40 {log}; exit 1; }}".format(
            script = ctx.file._script.path,
            log = log.path,
        ),
        env = {
            "SRCS": _paths(ctx.files.srcs),
            "TOP": ctx.attr.top,
            "LIB": ctx.file._lib.path,
            "CLOCK_PS": str(ctx.attr.clock_ps),
            "NETLIST": netlist.path,
            "STATS": stats.path,
        },
    )
    return [
        DefaultInfo(files = depset([netlist, stats])),
        OutputGroupInfo(log = depset([log])),
        NetlistInfo(netlist = netlist, top = ctx.attr.top),
    ]

yosys_synth = rule(
    implementation = _yosys_synth_impl,
    doc = "Maps Verilog to the cells of the technology.",
    attrs = dict(
        _TOOLS,
        srcs = attr.label_list(mandatory = True, allow_files = [".v"]),
        top = attr.string(mandatory = True),
        clock_ps = attr.int(mandatory = True),
        _script = attr.label(default = "//flow:synth.tcl", allow_single_file = True),
        _lib = attr.label(default = "@sky130_lib//file", allow_single_file = True),
    ),
)

_TECH = {
    "LIB": "@sky130_lib//file",
    "TECH_LEF": "@sky130_tech//file",
    "CELL_LEF": "@sky130_cells//file",
    "TRACKS": "@sky130_tracks//file",
    "PDN": "@sky130_pdn//file",
    "RC": "@sky130_rc//file",
    "RCX": "@sky130_rcx//file",
}

def _openroad_pnr_impl(ctx):
    info = ctx.attr.netlist[NetlistInfo]
    name = ctx.label.name
    outputs = {
        "DEF": ctx.actions.declare_file(name + ".def"),
        "NETLIST_OUT": ctx.actions.declare_file(name + ".v"),
        "SPEF": ctx.actions.declare_file(name + ".spef"),
        "METRICS": ctx.actions.declare_file(name + "_metrics.json"),
        "TIMING": ctx.actions.declare_file(name + "_timing.rpt"),
    }
    log = ctx.actions.declare_file(name + ".log")
    tech = {key: getattr(ctx.file, "_" + key.lower()) for key in _TECH}
    env = {key: f.path for key, f in outputs.items()}
    env.update({key: f.path for key, f in tech.items()})
    env.update({
        "NETLIST": info.netlist.path,
        "TOP": info.top,
        "CLOCK_PORT": ctx.attr.clock_port,
        "CLOCK_PS": str(ctx.attr.clock_ps),
        "UTILISATION": str(ctx.attr.utilisation),
        "THREADS": str(ctx.attr.threads),
    })
    _run(
        ctx,
        "PlaceAndRoute",
        [info.netlist, ctx.file._script] + tech.values(),
        outputs.values() + [log],
        "openroad -no_splash -no_settings -exit {script} > {log} 2>&1 || {{ tail -60 {log}; exit 1; }}".format(
            script = ctx.file._script.path,
            log = log.path,
        ),
        env = env,
        cpus = _four_cpus,
    )
    return [
        DefaultInfo(files = depset(outputs.values())),
        OutputGroupInfo(log = depset([log]), metrics = depset([outputs["METRICS"]])),
    ]

openroad_pnr = rule(
    implementation = _openroad_pnr_impl,
    doc = "Places and routes a netlist, then reports area, timing and rule violations.",
    attrs = dict(
        dict(_TOOLS, **{
            "_" + key.lower(): attr.label(default = label, allow_single_file = True)
            for key, label in _TECH.items()
        }),
        netlist = attr.label(mandatory = True, providers = [NetlistInfo]),
        clock_port = attr.string(default = "clk"),
        clock_ps = attr.int(mandatory = True),
        utilisation = attr.int(default = 40, doc = "Percent of the core area that the cells fill"),
        threads = attr.int(default = 4),
        _script = attr.label(default = "//flow:pnr.tcl", allow_single_file = True),
    ),
)
