Scratch, not for merging. AIR of llama.cpp 3e09b63's Metal kernels (MIT) with Windfall's patches from e3d3d7c, as WindfallMetal
e39f1ee compiled them for the RTX 3060 (WINDFALL_DUMP_AIR). File names: kernel-LOCALSIZE-tgBYTES (threadgroup memory set by the host
for slot 0). llama.cpp first makes each pipeline at 64x1x1; the other size is the one it dispatches.
Profile, ms in all (runs x avg us), Llama 3.2 3B Q4_K_M, GCN 1:
tg128 mul_mv_q4_K 1575.7 (21672 x 72.7), mul_mv_q6_K 453.9 (3741 x 121.3, max 1331), flash_attn_vec 177.5 (3612 x 49.1); 2677.6 in all
pp512 mul_mm_gcn_q4_K 1239.3 (332 x 3732.9), mul_mm_gcn_q6_K 225.8 (54 x 4182.2), flash_attn 105.0 (56 x 1875.1); 1608.7 in all
