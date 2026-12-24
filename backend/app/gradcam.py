from __future__ import annotations

from pathlib import Path
from typing import Tuple

import cv2
import numpy as np
import torch
from PIL import Image


class GradCAM:
    def __init__(self, model: torch.nn.Module):
        self.model = model
        self.activations = None
        self.gradients = None
        target = model.layer4[-1]
        target.register_forward_hook(self._forward_hook)
        target.register_full_backward_hook(self._backward_hook)

    def _forward_hook(self, module, inputs, output):
        self.activations = output.detach()

    def _backward_hook(self, module, grad_input, grad_output):
        self.gradients = grad_output[0].detach()

    def generate(self, tensor: torch.Tensor, class_index: int, original: Image.Image) -> Image.Image:
        self.model.zero_grad(set_to_none=True)
        logits = self.model(tensor.unsqueeze(0))
        logits[0, class_index].backward()

        weights = self.gradients.mean(dim=(2, 3), keepdim=True)
        cam = (weights * self.activations).sum(dim=1).squeeze()
        cam = torch.relu(cam)
        cam -= cam.min()
        if cam.max() > 0:
            cam /= cam.max()

        heatmap = cam.detach().cpu().numpy()
        heatmap = cv2.resize(heatmap, original.size)
        heatmap = np.uint8(255 * heatmap)
        heatmap = cv2.applyColorMap(heatmap, cv2.COLORMAP_JET)
        rgb = cv2.cvtColor(np.asarray(original.convert("RGB")), cv2.COLOR_RGB2BGR)
        overlay = cv2.addWeighted(rgb, 0.65, heatmap, 0.35, 0)
        return Image.fromarray(cv2.cvtColor(overlay, cv2.COLOR_BGR2RGB))
