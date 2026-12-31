"""Makes the identity of the installed tools an input of every action."""

def _eda_tools_impl(ctx):
    ctx.file("versions.txt", ctx.read("/opt/eda-tools.txt", watch = "yes"))
    ctx.file("BUILD.bazel", 'exports_files(["versions.txt"], visibility = ["//visibility:public"])\n')

eda_tools = repository_rule(
    implementation = _eda_tools_impl,
    doc = "Copies the store paths of the tools, so a new tool version makes the cache entries invalid.",
)
