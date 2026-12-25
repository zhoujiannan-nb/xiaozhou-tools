import io
p = '/usr/local/lib/python3.12/dist-packages/vllm/model_executor/models/qwen3_5.py'
s = io.open(p, encoding='utf-8').read()

SWEEP_FN = '''
def _gpu8_uva_sweep(model, tag):
    try:
        import os as _os
        if _os.environ.get("VLLM_EXTRA_UVA_OFFLOAD", "1") != "1":
            return
        import torch as _torch
        from vllm.utils.torch_utils import get_accelerator_view_from_cpu_tensor as _uva_view
        _tot = 0
        _n = 0
        _sel = [x for x in (_os.environ.get("VLLM_EXTRA_UVA_NAMES", "visual,embed_tokens,lm_head").split(",")) if x]
        for _nm, _p in list(model.named_parameters()):
            if _p.device.type != "cuda":
                continue
            if _sel and not any(("." + _seg + ".") in ("." + _nm + ".") for _seg in _sel):
                continue
            _nb = _p.data.numel() * _p.data.element_size()
            if _nb < 512 * 1024:
                continue
            _cpu = _p.data.detach().to(device="cpu").pin_memory()
            _p.data = _uva_view(_cpu)
            _p._vllm_is_uva_offloaded = True
            _tot += _nb
            _n += 1
        _torch.cuda.empty_cache()
        logger.info("UVA sweep[%s]: %d params, %.2f GiB; alloc=%.3f GiB", tag, _n, _tot / 1024**3, _torch.cuda.memory_allocated() / 1024**3)
    except Exception as _e:
        logger.warning("UVA sweep[%s] failed: %s", tag, _e)


'''
cls_anchor = 'class Qwen3_5ForConditionalGeneration(Qwen3VLForConditionalGeneration, IsHybrid):\n    supports_multimodal_pruning = True\n'
assert cls_anchor in s, 'class anchor not found'
cls_new = 'class Qwen3_5ForConditionalGeneration(Qwen3VLForConditionalGeneration, IsHybrid):\n    supports_multimodal_pruning = True\n\n    def process_weights_after_loading(self):\n        _gpu8_uva_sweep(self, "post-process")\n'
s = s.replace(cls_anchor, cls_new, 1)

lw_anchor = '''    def compute_logits_local(self, hidden_states: torch.Tensor) -> torch.Tensor:
        return self.language_model.compute_logits_local(hidden_states)

    def load_weights(self, weights: Iterable[tuple[str, torch.Tensor]]) -> set[str]:
        loader = AutoWeightsLoader(self)
        return loader.load_weights(weights, mapper=self.hf_to_vllm_mapper)
'''
assert lw_anchor in s, 'load_weights anchor not found'
lw_new = '''    def compute_logits_local(self, hidden_states: torch.Tensor) -> torch.Tensor:
        return self.language_model.compute_logits_local(hidden_states)

    def load_weights(self, weights: Iterable[tuple[str, torch.Tensor]]) -> set[str]:
        loader = AutoWeightsLoader(self)
        out = loader.load_weights(weights, mapper=self.hf_to_vllm_mapper)
        _gpu8_uva_sweep(self, "post-load")
        return out
'''
s = s.replace(lw_anchor, lw_new, 1)

# insert helper after module imports (first 'logger = ' line)
idx = s.find('\nlogger = ')
assert idx > 0, 'logger anchor not found'
idx_end = s.find('\n', idx + 1) + 1
s = s[:idx_end] + SWEEP_FN + s[idx_end:]

io.open(p, 'w', encoding='utf-8').write(s)
print('patched qwen3_5.py v6')
