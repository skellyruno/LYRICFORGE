# Optional performer analysis adapters
Source: https://github.com/opencv/opencv_zoo/tree/48b10fa505aeb51fbd127fc60a5c660040e823b7/models
All five model directories carry Apache-2.0 license files, retained here. Vendored person/palm wrappers correct NMS box coordinates; pose/hand wrappers otherwise unchanged. Model weights are not committed; the explicit offline pack setup verifies upstream Git LFS SHA256 and size. PPHumanSeg preprocessing follows upstream normalization. No automatic network use inside the editor.

Local adapters also route detector tensors by their feature dimensions and landmark tensors by exact verified ONNX output names to avoid backend enumeration order changes.
