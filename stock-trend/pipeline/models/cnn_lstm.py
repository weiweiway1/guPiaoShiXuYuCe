"""CNN-LSTM 编码器（方案 6.2 表：Conv1d(k=3) 局部形态 → LSTM——动量/反转形态切换捕捉者）。"""

import torch
import torch.nn as nn


class CNNLSTMModel(nn.Module):
    def __init__(self, input_dim: int, scalar_dim: int, emb_dim: int, num_stocks: int,
                 horizon: int, hidden: int = 64):
        super().__init__()
        self.emb = nn.Embedding(num_stocks, emb_dim)
        d_in = input_dim + emb_dim
        self.conv = nn.Sequential(
            nn.Conv1d(d_in, 32, kernel_size=3, padding=1), nn.ReLU(),
            nn.Conv1d(32, 32, kernel_size=3, padding=1), nn.ReLU(),
        )
        self.lstm = nn.LSTM(32, hidden, batch_first=True)
        d = hidden + scalar_dim
        self.head = nn.Sequential(nn.Linear(d, 64), nn.ReLU(), nn.Dropout(0.1))
        self.cls = nn.Linear(64, 3)
        self.qnt = nn.Linear(64, horizon * 3)     # h 步逐日累计收益 × {q05,q50,q95}
        self.horizon = horizon

    def forward(self, x_seq, x_scalar, stock_idx):
        emb = self.emb(stock_idx).unsqueeze(1).expand(-1, x_seq.size(1), -1)
        x = torch.cat([x_seq, emb], dim=-1)
        c = self.conv(x.transpose(1, 2)).transpose(1, 2)   # (B,60,32) 局部形态
        out, _ = self.lstm(c)
        rep = out[:, -1, :]
        h = self.head(torch.cat([rep, x_scalar], dim=-1))
        return self.cls(h), self.qnt(h).reshape(-1, self.horizon, 3)
