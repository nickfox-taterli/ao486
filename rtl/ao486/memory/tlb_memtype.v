/*
 * Copyright (c) 2014, Aleksander Osman
 * All rights reserved.
 * 
 * Redistribution and use in source and binary forms, with or without
 * modification, are permitted provided that the following conditions are met:
 * 
 * * Redistributions of source code must retain the above copyright notice, this
 *   list of conditions and the following disclaimer.
 * 
 * * Redistributions in binary form must reproduce the above copyright notice,
 *   this list of conditions and the following disclaimer in the documentation
 *   and/or other materials provided with the distribution.
 * 
 * THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
 * AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
 * IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
 * DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
 * FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
 * DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
 * SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
 * CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
 * OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
 * OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
 */

`include "defines.v"

module tlb_memtype(
    input [31:0]            physical,
    
    output                  cache_disable,
    output                  write_transparent
);

//------------------------------------------------------------------------------

assign cache_disable = (physical[31:4] >= 28'h000A000 && physical[31:4] < 28'h000C000);

`ifdef AO486_WRITE_THROUGH
// 指令缓存失效后会重新读外面, 看不到数据缓存里还没写回的字节.
// 这里让数据缓存直写, Linux 修补代码后就能取到新指令.
assign write_transparent = 1'b1;
`else
assign write_transparent = (physical[31:4] >= 28'h000A000 && physical[31:4] < 28'h000C000);
`endif

//------------------------------------------------------------------------------

// synthesis translate_off
wire _unused_ok = &{ 1'b0, physical[3:0], 1'b0 };
// synthesis translate_on

//------------------------------------------------------------------------------

endmodule
