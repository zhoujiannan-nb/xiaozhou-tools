# gpu8 释放前清理记录（2026-12-28 03:40–03:43 CST）

对应需求 `REQUIREMENTS.md` R14 / K1–K4。gpu8（`115.231.162.180`）计划 **2026-12-28 09:00 CST** 释放；用户要求 9 点前把**我们的**非系统文件（代码/脚本/临时文件/容器/镜像）清掉并停服务，开源模型权重可不删。
执行方式：本地 `clean_gpu8.sh`（`ssh gpu8 "bash -s"` 重定向），产物 `clean_out.txt`（前后对照）、`s6_out.txt`（卡死的最后一个容器/镜像）、`s8_out.txt`（最终状态复查）。

## 删了什么（全部在 gpu8 上，2026-12-28 03:40:42–03:40:54 CST）

| 类别 | 删除内容 |
|---|---|
| 我们的容器（6） | `qwen-vision10fps`（vllm-sm89:0.33.0，12-25 19:05Z 创建，我们最后一个 vLLM:9007 实例；`docker rm -f` 首次报 `PID 2682533 is zombie and can not be killed`，随后 shim 退出为 `Exited (137)`，`docker rm -f` 成功移除）、`qwen-27b-sidecar`（9012 sidecar，Up 27h）、`qwen38-27b-vl`、`qwen-vision10fps-sidecar`、`vllm-qwen38`、`qwen9007w4a16` |
| 我们的镜像（9） | `vllm-sm89:0.33.0-uva2` … `-uva9`（8×18.2 GB）+ `vllm-sm89:0.33.0`（18.2 GB），共 ≈164 GB（`docker images` 20 个 → 10 个 → 8 个；每层只删一份，`rmi` 输出逐层 `Deleted: sha256:…`） |
| 我们的部署目录 | `/data/models/deploy/{qwen38-27b-vl (3.7G), Qwen3.8-Flash-Next-W4A16-AutoRound-server-vision10fps (1.4M), Qwen3.8-Flash-Next-W4A16-AutoRound-server (1.7G), Qwen3.8-Flash-Next-AWQ-INT4-server (34M)}`（代码/补丁/sidecar 与附带权重，共 ≈5.4 GB） |
| 我们的 `/tmp` 文件（142 项） | `bench*.py`、`probe_*.py`、`test_sidecar_*.py`、`test_stream_*.py`、`session*.py(.bak/.new)`、`vl_*.py`、`vllm_*.py`、`q33/v33/tfx` 等临时构建目录与日志、`*.jpg` 探针图、`vision10fps-before-session-*.tar` …（`tmp removed=142 missing=0`，复查 `left=0`） |
| 杂项 | `/opt/download_qwen38_fp8.sh`、`/qwen_run.sh.orig`；清空 `/root/.bash_history`（原 29,880 B，含我们 12-25～12-27 的命令历史） |

## 清理后复查（`clean_out.txt` AFTER / `s6_out.txt` / `s8_out.txt`）

- `docker ps -a`：只剩**非我们**的 —— `dcgm-exporter`、`node-exporter`（都 Up 7 weeks，监控）与 11 月至 3 周前就已停止的 `maya-a / maya-b / maya-router / maya-glm53flash`（`Exited (0) 3 weeks ago` / `11 days ago`）。
- `docker images`：只剩 `maya:1.1.93-cuda13-vision`、`maya:rollback-20261204-p8prod`、`lazymio/vllm-backport:latest-sm89`、`nvidia/dcgm-exporter`、`prom/node-exporter`、`ai_river:latest`、`cude-env:1.0.0`、`nvidia/cuda:13.0.0-devel-ubuntu24.04`、`docker.m.daocloud.io/nvidia/cuda:13.0.0-devel-ubuntu24.04`、`nginx:1.25`（均为清理前既有）。
- `/data/models/deploy/`：只剩 `Qwen3.8-Flash-Next-W4A16-AutoRound-server-cvec`（664 K，opt 属主，2026-11-08 既有，非本次会话产物）。
- `nvidia-smi`（03:42:56）：8 张卡全部 **1 MiB / 24564 MiB、0 % 利用率**，无计算进程（`--query-compute-apps` 空）；9007 / 9010 / 9011 / 9012 无监听（仅剩系统既有 `9000` hpot.py 与 `9001` ainode_mgr）。
- 进程表：无我们起的 python/vllm/uvicorn/sidecar/node；只剩系统与监控（networkd-dispatcher、unattended-upgrade、ainode_mgr、uaibasic-node、hpot.py、node_exporter）。
- `/tmp` 2026-12-25 之后新增项：仅 `/tmp/__pycache__`（1,428 B，12-25 11:56，非本次会话产物）。
- `df -h /`：`/` 297G→286G used（72%→69%），`/data` 1.2T used（36%）不变（/data 上删的 5.4 GB 在 1.2T 级不显示）。
- 本地：8787 / 9022 / 7501 / 9333 服务（03:23 由演示启动的 detached 进程）已停，端口无监听；隔离 Chrome 0 个（用户自己的 Chrome / 7500 实例 PID 13540 未触碰）。

## 没动的东西（不是我们的，或用户说可留）

- `/data/models/` 下的**开源模型权重**：`Qwen3.8-Flash-Next-AWQ-INT4` 180G、`Qwen3.8-Flash-Next-FP8` 173G、`Qwen3.8-Flash-Next-W4A16-AutoRound` 169G、`GLM-5.3-Flash-exl3-4.05bpw` 161G、`GLM-5.3-Flash-DFlash2`、`Qwen3.8-27B-FP8`、`Qwen3.8-27B-Uncensored-FP8`、`readme.md`、`refusal-directions`、`.cache/`（用户：「开源模型无所谓懒得删都可以」）。
- 机器既有/他人/监控：`/tmp` 下 2026-10 的大目录（`moeref` 48G、`mtp1..4`、`strata_mtp*`、`rr_*`、`gp` 等）、`/tmp` 12-24 的 miniredis 测试残留（约 40 个 4 KB 目录 + `inspect_sess.mjs` + `dsh-spill-1aNGtk`）、`/home/mini-work/*`（12-08～12-16）、`/root/mini-work`、`/var/tmp/strata-dsv4-ctx`、`/opt/{copt72,hpot,Strata}`、`maya-*` 容器/镜像、`ai_river`、`lazymio/vllm-backport`、`nginx`、`cuda` 镜像。

## 文件

- `clean_out.txt`：主清理脚本的前后对照输出（BEFORE/AFTER、容器/镜像/deploy/`/tmp` leftover=0、`df`）。
- `s6_out.txt`：最后一个卡死的 `qwen-vision10fps` 容器与 `vllm-sm89:0.33.0` 镜像的移除 + 复查。
- `s8_out.txt`：最终复查（时间、`nvidia-smi`、监听端口、进程、`docker ps -a`、deploy、`/tmp` 新增）。
