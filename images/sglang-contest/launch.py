import os,sys,json
from pathlib import Path
from transformers import AutoConfig, PretrainedConfig

class Qwen4PoolConfig(PretrainedConfig):
    model_type="qwen4_native"

AutoConfig.register("qwen4_native",Qwen4PoolConfig)
if __name__=="__main__":
    from safetensors.torch import save_file
    import tempfile
    target=Path(tempfile.mkdtemp())
    for f in (Path(os.environ['RC_DATA'])/'token/tokenizer-compat').iterdir():
        if f.name in ('tokenizer.json','tokenizer_config.json','chat_template.jinja','merges.txt','vocab.json'):
            (target/f.name).symlink_to(f.resolve())
    # Only the 10 QSA layers need paged KV. 30 GDN states live in the model.
    cfg=dict(architectures=['Qwen4NativeForCausalLM'],model_type='qwen4_native',
        hidden_size=2048,num_attention_heads=16,num_key_value_heads=2,head_dim=256,
        intermediate_size=512,num_hidden_layers=10,num_gdn_layers=30,
        max_position_embeddings=131072,vocab_size=248320,bos_token_id=248044,
        eos_token_id=[248046,248044],pad_token_id=248044,dtype='bfloat16')
    (target/'config.json').write_text(json.dumps(cfg))
    save_file({},target/'model.safetensors')
    from sglang.launch_server import run_server,prepare_server_args,load_plugins
    load_plugins()
    run_server(prepare_server_args(['--model-path',str(target)]+sys.argv[1:]))
