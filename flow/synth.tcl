# Maps the design to SkyWater 130 nm cells
yosys -import

read_liberty -lib -ignore_miss_func $::env(LIB)
foreach src $::env(SRCS) { read_verilog -sv $src }
hierarchy -check -top $::env(TOP)
synth -top $::env(TOP) -flatten
dfflibmap -liberty $::env(LIB)
abc -liberty $::env(LIB) -D $::env(CLOCK_PS) -dont_use sky130_fd_sc_hd__probe* -dont_use sky130_fd_sc_hd__lpflow_*
setundef -zero
hilomap -singleton -hicell sky130_fd_sc_hd__conb_1 HI -locell sky130_fd_sc_hd__conb_1 LO
splitnets
opt_clean -purge
check -assert -mapped
write_verilog -noattr -noexpr -nohex -nodec $::env(NETLIST)
tee -q -o $::env(STATS) stat -json -liberty $::env(LIB)
