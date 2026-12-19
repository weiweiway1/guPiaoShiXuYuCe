"""LSTM + 时间维加性注意力（方案 6.2 表：注意力权重可视化＝可解释性卖点）。"""

import torch
import torch.nn as nn


class LSTMAttentionModel(nn.Module):
    def __init__(self, input_dim: int, scalar_dim: int, emb_dim: int, num_stocks: int,
                 horizon: int, hidden: int = 64):
        super().__init__()
        self.emb = nn.Embedding(num_stocks, emb_dim)
        self.lstm = nn.LSTM(input_dim + emb_dim, hidden, batch_first=True)
        # 加性注意力 score(h) = v^T tanh(W h)
        self.attn_w = nn.Linear(hidden, hidden)
        self.attn_v = nn.Linear(hidden, 1, bias=False)
        d = hidden + scalar_dim
        self.head = nn.Sequential(nn.Linear(d, 64), nn.ReLU(), nn.Dropout(0.1))
        self.cls = nn.Linear(64, 3)
        self.qnt = nn.Linear(64, horizon * 3)     # h 步逐日累计收益 × {q05,q50,q95}
        self.horizon = horizon
        self.last_attn = None   # 可解释性：保留最近一次前向的注意力权重 (B,60)

    def forward(self, x_seq, x_scalar, stock_idx):
        emb = self.emb(stock_idx).unsqueeze(1).expand(-1, x_seq.size(1), -1)
        x = torch.cat([x_seq, emb], dim=-1)
        out, _ = self.lstm(x)                              # (B,60,H)
        score = self.attn_v(torch.tanh(self.attn_w(out)))  # (B,60,1)
        alpha = torch.softmax(score, dim=1)                # 时间维注意力
        self.last_attn = alpha.detach()
        rep = (alpha * out).sum(dim=1)                     # 加权汇聚
        h = self.head(torch.cat([rep, x_scalar], dim=-1))
        return self.cls(h), self.qnt(h).reshape(-1, self.horizon, 3)

    def attention_weights(self) -> torch.Tensor:
        """最近一次前向的注意力分布（绘图用：模型在动量期与反转期分别看哪里）。"""
        if self.last_attn is None:
            raise RuntimeError("需先执行 forward")
        return self.last_attn.squeeze(-1)
