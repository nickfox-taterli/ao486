// 连同译码器判断是否消费前缀的逻辑一起对照. 旧值, 输入长度和复位都不做假设.
module decode_step(
    input clk, rst_n, dec_reset, micro_busy, instr_prefix,
    input [3:0] fetch_valid, prefix_count, consume_count_local,
    input [63:0] fetch,
    output [3:0] dec_acceptable, decoder_count,
    output [95:0] decoder
);
    decode_regs buffer(
        .clk(clk), .rst_n(rst_n), .dec_reset(dec_reset),
        .fetch_valid(fetch_valid), .fetch(fetch), .prefix_count(prefix_count),
`ifdef AO486_HP
        .hold(!instr_prefix && (dec_reset || micro_busy)),
        .advance(instr_prefix ? 4'd1 : consume_count_local),
`else
        .consume_count(instr_prefix ? 4'd1 : dec_reset || micro_busy ? 4'd0 : consume_count_local),
`endif
        .dec_acceptable(dec_acceptable), .decoder_count(decoder_count), .decoder(decoder)
    );
endmodule
