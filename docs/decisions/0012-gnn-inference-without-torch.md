# 12. Run the GNN with NumPy and SciPy, not PyTorch

Date: 2026-12-18 · Status: accepted

**Context.** Phase 2 serves the k-NN GraphSAGE from airfrans-fno-gnn (4 `SAGEConv` layers,
32 channels, ~5k parameters). The obvious route is to depend on `torch` and `torch_geometric`
and call `afrans.inference.predict_case`.

**Options.**
1. Import afrans + torch + PyG. Same code as training, but ~1 GB of wheels in the API image,
   a CPU-wheel index to configure for uv, and PyG pins (torch 2.16 already breaks PyG 2.8.1).
2. Call the Cloud Run what-if API. No local model, but it only accepts its 20 exported
   airfoils, and every prediction becomes a network call.
3. Re-implement the forward pass. One SAGEConv with PyG's defaults is
   `h' = W_l * mean(neighbours) + b_l + W_r * h`; with ReLU between layers that is a few NumPy
   matrix products and one sparse "neighbour mean" product.

**Decision.** Option 3 (`app/surrogate/gnn.py`). `model.pt` is read with a restricted unpickler
that only accepts tensors and plain values (like `torch.load(weights_only=True)`), so a
tampered model file can't run code.

**Why.** Small image, no GPU-index plumbing, and the model is 60 readable lines. The risk is
silently diverging from PyG; `tests/test_gnn.py` checks against outputs PyTorch 2.10 + PyG 2.8.1
wrote for the same weights (`tests/data/`, max difference 1e-7).

**Limits.** Any architecture change in airfrans-fno-gnn (edge features, MeshGraphNet) needs the
NumPy version updated too. If the model grows past what NumPy runs comfortably, go back to
option 1 or 2.
