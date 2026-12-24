# 两阶段盲评汇总（第六轮任务 C）

- 材料性质：`synthetic_self_test_not_model_result`
- 虚构自测数据：以下全部数字来自 synthetic 夹具，不是真人评审结论。
- 评审：reviewer_1（1 人）
- 状态：pending_review · 待评：未检测到任何作答，不生成偏好、识别或问题结论。

## 偏好（已按私有映射还原为版本）

作答 0/4（决断 0 · 跳过 0 · 未评 4）

| 版本 | 胜 | 负 | 平 |
| --- | --- | --- | --- |
| fake-A | 0 | 0 | 0 |
| fake-B | 0 | 0 | 0 |

位置偏好：左 0 · 右 0 · 平 0 · 跳过 0

## 身份辨识

身份辨识待评：没有已作答条目。

## 问题标注

问题标注待评：没有任何已评审侧。

## 备用回复/异常组

任一侧任一轮 degraded=true（备用回复）或 status 为 exception/missing 的整组。
受影响组：3（s1_0a1912f19a25, s1_8d903f2e00e6, s1_cf7ccc598f5d）

剔除整组后：

| 版本 | 胜 | 负 | 平 |
| --- | --- | --- | --- |
| fake-A | 0 | 0 | 0 |
| fake-B | 0 | 0 | 0 |

## 评审间一致性

只有一位评审，不计算评审间一致性；单人结果不外推，也不伪装成多人。

> 左右位置平衡：{"syn_case_umbrella": {"pairs": 2, "version_a_left": 1, "version_a_right": 1, "abs_diff": 0}, "syn_case_cooking": {"pairs": 2, "version_a_left": 1, "version_a_right": 1, "abs_diff": 0}}

> AI生成（工具汇总，非真人结论）
