"""LSTM 编码器（方案 6.2 表：末步隐状态）。"""

import torch
import torch.nn as nn


class LSTMModel(nn.Module):
    """x_seq (B,60,d) + embedding 每步拼接 → LSTM → 末步隐状态 + 标量拼接 → 多任务头。"""

    def __init__(self, input_dim: int, scalar_dim: int, emb_dim: int, num_stocks: int,
                 horizon: int, hidden: int = 64, num_layers: int = 1):
        super().__init__()
        self.emb = nn.Embedding(num_stocks, emb_dim)
        self.lstm = nn.LSTM(input_dim + emb_dim, hidden, num_layers=num_layers,
                            batch_first=True)
        d = hidden + scalar_dim
        self.head = nn.Sequential(nn.Linear(d, 64), nn.ReLU(), nn.Dropout(0.1))
        self.cls = nn.Linear(64, 3)               # UP/FLAT/DOWN
        self.qnt = nn.Linear(64, horizon * 3)     # h 步逐日累计收益 × {q05,q50,q95}
        self.horizon = horizon

    def forward(self, x_seq, x_scalar, stock_idx):
        emb = self.emb(stock_idx).unsqueeze(1).expand(-1, x_seq.size(1), -1)
        x = torch.cat([x_seq, emb], dim=-1)
        out, _ = self.lstm(x)
        rep = out[:, -1, :]                        # 末步隐状态
        h = self.head(torch.cat([rep, x_scalar], dim=-1))
        return self.cls(h), self.qnt(h).reshape(-1, self.horizon, 3)
