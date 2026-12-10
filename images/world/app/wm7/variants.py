"""Skip each block's context forward (WM7_SKIP_CTX=1; changes the picture).

Every block runs len(denoising_step_list) generator forwards and drops the clean-context forward that rewrites the
block's KV (the last denoising step's KV stays). Every rank runs the same pipeline code, so under Ulysses all ranks
skip the same call.
"""
_INSTALLED = []


def install(pipeline_cls) -> None:
    if _INSTALLED:
        return
    _INSTALLED.append(pipeline_cls)
    orig = pipeline_cls.generate_next_block

    def generate_next_block(self, noise_block):
        gen = self.generator
        inner = gen.forward
        skip_at = len(self.denoising_step_list) + 1
        seen = 0

        def forward(*args, **kwargs):
            nonlocal seen
            # The block's denoising and context forwards pass this keyword; the first block's clean-prefix
            # forward does not and is never skipped.
            if "replace_first_timestep_and_noise_latents" in kwargs:
                seen += 1
                if seen == skip_at:
                    return None
            return inner(*args, **kwargs)

        gen.forward = forward
        try:
            return orig(self, noise_block)
        finally:
            del gen.forward

    pipeline_cls.generate_next_block = generate_next_block
