import json
from pathlib import Path


def test_wan21_native_api_workflow_has_required_core_nodes_and_models():
    path = Path(__file__).parents[1] / "workflows" / "wan2.1_t2v_1.3b_native_api.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    graph = payload["workflow"]

    expected = {
        "CLIPLoader", "VAELoader", "UNETLoader", "CLIPTextEncode",
        "EmptyHunyuanLatentVideo", "ModelSamplingSD3", "KSampler",
        "VAEDecode", "CreateVideo", "SaveVideo",
    }
    assert {node["class_type"] for node in graph.values()} == expected
    assert graph["37"]["inputs"]["unet_name"] == "wan2.1_t2v_1.3B_fp16.safetensors"
    assert graph["38"]["inputs"]["clip_name"] == "umt5_xxl_fp8_e4m3fn_scaled.safetensors"
    assert graph["38"]["inputs"]["type"] == "wan"
    assert graph["39"]["inputs"]["vae_name"] == "wan_2.1_vae.safetensors"


def test_wan21_native_api_workflow_has_short_valid_video_profile():
    path = Path(__file__).parents[1] / "workflows" / "wan2.1_t2v_1.3b_native_api.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    graph = payload["workflow"]

    assert graph["40"]["inputs"]["width"] == 832
    assert graph["40"]["inputs"]["height"] == 480
    assert graph["40"]["inputs"]["length"] == 33
    assert graph["49"]["inputs"]["fps"] == 16
    assert graph["3"]["inputs"]["steps"] == 6
    assert graph["50"]["inputs"]["format"] == "auto"
    assert graph["50"]["inputs"]["format.codec"] == "auto"
    assert graph["50"]["inputs"]["codec"] == "auto"
    assert graph["50"]["inputs"]["video"] == ["49", 0]


def test_wan21_native_api_workflow_bindings_point_to_real_node_inputs():
    path = Path(__file__).parents[1] / "workflows" / "wan2.1_t2v_1.3b_native_api.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    graph = payload["workflow"]
    for name, dotted_path in payload["bindings"].items():
        node_id, input_name = dotted_path.split(".inputs.", 1)
        assert node_id in graph, name
        assert input_name in graph[node_id]["inputs"], name
