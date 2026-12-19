"""Transformer-Encoder（方案 6.2 表：2 层 d_model=64 + 可学习位置编码）。"""

import torch
import torch.nn as nn


class TransformerModel(nn.Module):
    def __init__(self, input_dim: int, scalar_dim: int, emb_dim: int, num_stocks: int,
                 horizon: int, window_l: int = 60, d_model: int = 64,
                 nhead: int = 4, num_layers: int = 2):
        super().__init__()
        self.emb = nn.Embedding(num_stocks, emb_dim)
        d_in = input_dim + emb_dim
        self.proj = nn.Linear(d_in, d_model)
        self.pos = nn.Parameter(torch.randn(1, window_l, d_model) * 0.02)  # 可学习位置编码
        layer = nn.TransformerEncoderLayer(
            d_model=d_model, nhead=nhead, dim_feedforward=128,
            dropout=0.1, batch_first=True, norm_first=True,
        )
        self.encoder = nn.TransformerEncoder(layer, num_layers=num_layers)
        d = d_model + scalar_dim
        self.head = nn.Sequential(nn.Linear(d, 64), nn.ReLU(), nn.Dropout(0.1))
        self.cls = nn.Linear(64, 3)
        self.qnt = nn.Linear(64, horizon * 3)     # h 步逐日累计收益 × {q05,q50,q95}
        self.horizon = horizon

    def forward(self, x_seq, x_scalar, stock_idx):
        emb = self.emb(stock_idx).unsqueeze(1).expand(-1, x_seq.size(1), -1)
        x = torch.cat([x_seq, emb], dim=-1)
        h = self.proj(x) + self.pos[:, : x_seq.size(1)]
        h = self.encoder(h)
        rep = h[:, -1, :]                                   # 末步表征
        z = self.head(torch.cat([rep, x_scalar], dim=-1))
        return self.cls(z), self.qnt(z).reshape(-1, self.horizon, 3)
