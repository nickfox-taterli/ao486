# 这里只在换版本或改了 DDR 参数时跑一次, 后面直接拿 DCP 用.
set here [file dirname [file normalize [info script]]]
create_project -in_memory -part xc7a100tfgg676-2
set_param general.maxThreads 4
create_ip -name mig_7series -vendor xilinx.com -library ip -module_name ddr3_intf -dir [pwd]/ip -force
set_property CONFIG.XML_INPUT_FILE $here/ddr3.prj [get_ips ddr3_intf]
generate_target all [get_ips ddr3_intf]
synth_ip [get_ips ddr3_intf]
