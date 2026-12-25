"""Compact CNN used for all three imaging modalities (separate weights per modality).

PyTorch is optional: importing this module without torch installed is safe;
`build_model` raises ImportError, and the registry falls back to the demo baseline.
"""

from __future__ import annotations

try:
    import torch
    from torch import nn

    TORCH_AVAILABLE = True
except Exception:  # pragma: no cover - depends on environment
    torch = None
    nn = None
    TORCH_AVAILABLE = False


if TORCH_AVAILABLE:

    class LiverCNN(nn.Module):
        """4 conv blocks -> global average pool -> dropout -> linear. Input: 1x224x224."""

        def __init__(self, n_classes: int = 2):
            super().__init__()

            def block(cin: int, cout: int) -> nn.Sequential:
                return nn.Sequential(
                    nn.Conv2d(cin, cout, 3, padding=1, bias=False),
                    nn.BatchNorm2d(cout),
                    nn.ReLU(inplace=True),
                    nn.Conv2d(cout, cout, 3, padding=1, bias=False),
                    nn.BatchNorm2d(cout),
                    nn.ReLU(inplace=True),
                    nn.MaxPool2d(2),
                )

            self.features = nn.Sequential(block(1, 16), block(16, 32), block(32, 64), block(64, 128))
            self.head = nn.Sequential(nn.AdaptiveAvgPool2d(1), nn.Flatten(), nn.Dropout(0.4),
                                      nn.Linear(128, n_classes))

        def embed(self, x):
            """The 128 pooled features, also used to measure how familiar an image is."""
            return self.head[:2](self.features(x))

        def forward(self, x):
            return self.head[2:](self.embed(x))


def build_model(n_classes: int = 2):
    if not TORCH_AVAILABLE:
        raise ImportError("PyTorch is not installed")
    return LiverCNN(n_classes)
