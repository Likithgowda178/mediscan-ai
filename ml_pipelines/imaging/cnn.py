"""Compact CNN used for all three imaging modalities (separate weights per modality)."""

from __future__ import annotations

from torch import nn


def _block(cin: int, cout: int) -> nn.Sequential:
    return nn.Sequential(
        nn.Conv2d(cin, cout, 3, padding=1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(inplace=True),
        nn.Conv2d(cout, cout, 3, padding=1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(inplace=True),
        nn.MaxPool2d(2),
    )


class LiverCNN(nn.Module):
    """4 conv blocks -> global average pool -> dropout -> linear. Input: 1x224x224."""

    def __init__(self, n_classes: int = 2):
        super().__init__()
        self.features = nn.Sequential(_block(1, 16), _block(16, 32), _block(32, 64), _block(64, 128))
        self.head = nn.Sequential(nn.AdaptiveAvgPool2d(1), nn.Flatten(), nn.Dropout(0.4),
                                  nn.Linear(128, n_classes))

    def embed(self, x):
        """The 128 pooled features, also used to measure how familiar an image is."""
        return self.head[:2](self.features(x))

    def forward(self, x):
        return self.head[2:](self.embed(x))
