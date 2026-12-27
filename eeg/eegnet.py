"""Compact neural network for EEG."""
import numpy as np
import torch
from torch import nn


class EEGNet(nn.Module):
    """Compact network for EEG (after Lawhern et al., 2018)."""

    def __init__(self, channels=30, samples=375, f1=8, d=2, f2=16, drop=0.5):
        super().__init__()
        self.net = nn.Sequential(
            nn.Conv2d(1, f1, (1, 63), padding="same", bias=False), nn.BatchNorm2d(f1),
            nn.Conv2d(f1, f1 * d, (channels, 1), groups=f1, bias=False), nn.BatchNorm2d(f1 * d), nn.ELU(),
            nn.AvgPool2d((1, 4)), nn.Dropout(drop),
            nn.Conv2d(f1 * d, f1 * d, (1, 15), padding="same", groups=f1 * d, bias=False),
            nn.Conv2d(f1 * d, f2, 1, bias=False), nn.BatchNorm2d(f2), nn.ELU(),
            nn.AvgPool2d((1, 8)), nn.Dropout(drop), nn.Flatten(), nn.Linear(f2 * (samples // 32), 1))

    def forward(self, x):
        return self.net(x[:, None]).squeeze(1)


def fit_net(x, y, w, seed, epochs=40):
    torch.manual_seed(seed)
    net, xt = EEGNet(x.shape[1], x.shape[2]), torch.from_numpy(np.clip(x, -10, 10))
    yt, wt = torch.tensor(y, dtype=torch.float32), torch.tensor(w, dtype=torch.float32)
    opt = torch.optim.AdamW(net.parameters(), 1e-3, weight_decay=1e-2)
    for _ in range(epochs):
        net.train()
        for b in torch.randperm(len(y)).split(64):
            opt.zero_grad()
            loss = (nn.functional.binary_cross_entropy_with_logits(net(xt[b]), yt[b], reduction="none") * wt[b]).mean()
            loss.backward()
            opt.step()
    net.eval()
    return net


def run_net(net, x):
    with torch.no_grad():
        return torch.sigmoid(net(torch.from_numpy(np.clip(x, -10, 10)))).numpy()
