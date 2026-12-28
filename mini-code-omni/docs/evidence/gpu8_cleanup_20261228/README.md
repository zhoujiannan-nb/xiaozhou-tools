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

## 追加：深度清理 —— 删到只剩干净系统（2026-12-28 08:19:37–08:22:33 CST）

用户在 08:17 追加要求：「gpu8删除到就剩干净系统就行」。即在上表基础上，把**其余非系统数据/业务数据/他人目录/开源权重**也清掉，
只保留 OS / 驱动 / 平台节点代理（`ainode_mgr`、`uaibasic-node`、`uai_agent`、`hpot`）、监控 exporter（`dcgm-exporter`、`node-exporter`）
与 `/data/monitoring-agent`；清理前盘点见 `deep_before.txt`。

| 阶段 | 删除内容 | 证据 |
|---|---|---|
| ① Docker（08:19:37–08:19:45） | 删容器 `maya-b` / `maya-a` / `maya-router` / `maya-glm53flash`；删镜像 `maya:1.1.93-cuda13-vision`、`maya:rollback-20261204-p8prod`、`lazymio/vllm-backport:latest-sm89`（25.2G）、`ai_river:latest`、`cude-env:1.0.0`、`nvidia/cuda:13.0.0-devel-ubuntu24.04`（2 tag）、`nginx:1.25`；删卷 `maya-glm53flash` / `maya_home` / `maya_home_a` / `maya_home_b`；`docker system prune`。**保留** `dcgm-exporter`、`node-exporter` 两容器及其镜像 | `deep_stage1_out.txt`（`docker ps -a` / `images` / `system df`） |
| ② 文件（08:19:37–08:20:xx） | `/data/models`（740G 开源权重含 `deploy/Qwen3.8-…-server-cvec`）、`/data/strata`（455G）、`/data/dsh_bench`（1.1G）、`/data/maya`、`/data/maya-deploy`、`/data/deploy`、`/data/.ms_cache`、`/data/maya-deploy-predownload.log`；`/tmp` 全部（除 `.X11-unix`/`.XIM-unix`/`systemd-private-*`，原 89G）；`/var/tmp/{strata-dsv4-ctx,srv147.py}`；`/opt/{copt72,Strata}`；`/home/{ai-deploy,ai-work,ai_work,batch-task,batch-task_backup,boht,chongxin,deploy-v4,image_make,ldk,mini-work,qzx,single-task,sophon2,tools,version,zjn_test,zyy,mgr,rule.txt}`；`/root` 下除 `.ssh`/`.bashrc`/`.profile` 外全部（`.cache` 4.1G、`.debug` 1.2G、`.cursor-server` 545M、`.npm` 380M、`ms-venv`、`mini-work`、散落空文件等） | `deep_stage1_out.txt`（`/data` 仅 `lost+found`+`monitoring-agent`；`/home` 仅 `ai_node`/`ai-servers`/`docker`/`home`/`opt`/`uai_agent`；`/root` 仅 3 项） |
| ③ 根下散落 + 日志 + docker 缓存（08:22:08–08:22:09） | `/ai_data`（**60G** 业务 dispatch 数据集 `inference/{current,v202606..v202609}` + `real/`）；`/tmp_sha_gpu8.txt` `/tmp_sha_n5.txt` `/tmp_sz_gpu8.txt` `/tmp_sz_n5.txt`、`/eval` `/out` `/patch` `/res` `/scripts` `/models`；`journalctl --vacuum-size=50M`（释放 3.9G）；`apt-get clean`；`docker builder prune -a -f` / `docker system prune -a -f`（回收 0B，保留的 exporter 均在用） | `deep_stage2_out.txt` |
| ④ 节点目录里的业务数据（08:22:33） | `/home/ai_node/cs`（**24G** 各城市 dispatch 实验产物 `boht_11-28` 等）；截断日志 `/home/ai_node/logs/{cron.log,mgr.log,panic.out}`（原 2.3G，保留文件本身给 cron/watchdog 追加）；保留 `/home/ai_node/{mgr,code,inference,finetune,models,offline,online,watchdog_node.sh,…}`（平台节点软件，`ainode_mgr` 正在运行） | `deep_stage3_out.txt` |

**最终状态（08:22:33，`deep_stage3_out.txt` / `deep_stage2_out.txt`）**：

- `df -h`：`/dev/sda2` 439G → used **38G（10%）**（清理前 286G / 69%）；`/data` 3.5T → used **60K（1%）**（清理前 1.2T / 36%）
- 根盘剩余大头全是系统/平台件：`/usr` 17G（含 CUDA 13.0 4.4G）、`/var` 11G（`/var/lib/docker` 9.9G —— `docker system df` 只显示 195.9MB 镜像 + 1.03GB 容器，overlay2 里 7.0G+370M 两个 `cache-id` 层 prune 回收 0B，未手工动 docker 内部目录；journal 347M）、`/home` 1.7G（`ai_node` 1.4G + `ai-servers` 288M + `uai_agent` 8M + `docker/home/opt` 约 0.3M）、`/boot` 573M、`/opt`（`containerd` + `hpot`）
- Docker：`docker ps -a` 仅 `dcgm-exporter`、`node-exporter`（Up 7 weeks）；`docker images` 仅 `nvidia/dcgm-exporter:latest` 170MB、`prom/node-exporter:26MB`；`docker system df` 无卷、无 build cache、可回收 0B
- GPU：8 卡全部 **1 MiB、0 %**，无计算进程
- 平台代理全部存活：`ainode_mgr`（PID 3532，:9001）、`uaibasic-node`（7970）、`uai_agent/agent`（4146670，:9107）、`hpot.py`（2684421，:9000/9200/…）、`node_exporter`（:9100）、`dcgm-exporter`（:9400）、`sshd`（:22）
- 本地：用户自己的 Chrome / 7500（PID 13540）仍未触碰；本地 8787/9022/7501/9333 无监听

## 没动的东西（03:40 那轮保留的，已在 08:19–08:22 深度清理中删除）

- 03:40 轮按「开源模型无所谓懒得删」保留了 `/data/models/` 开源权重（`Qwen3.8-Flash-Next-AWQ-INT4` 180G、`-FP8` 173G、`-W4A16-AutoRound` 169G、`GLM-5.3-Flash-exl3-4.05bpw` 161G、`GLM-5.3-Flash-DFlash2`、`Qwen3.8-27B-FP8`、`Qwen3.8-27B-Uncensored-FP8`、`readme.md`、`refusal-directions`、`.cache/`）以及机器既有/他人的 `/tmp` 10 月大目录、`/home/*`、`/root/*`、`/opt/{copt72,Strata}`、`/var/tmp/strata-dsv4-ctx`、`maya-*` 容器/镜像、`ai_river`、`lazymio/vllm-backport`、`nginx`、`cuda` 镜像 —— **这些已在 08:19–08:22 深度清理里全部删除**（见上表）。
- 深度清理后仍保留（= 干净系统 + 平台节点件）：OS（`/usr`、`/boot`、`/etc`、`/var` 系统数据、`/swap.img` 8G）、`/data/monitoring-agent` 与 `/data/lost+found`、`/home/ai_node`（`ainode_mgr` 节点软件，`cs` 已删）、`/home/ai-servers`（`uaibasic-node`）、`/home/uai_agent`、`/opt/hpot`、`/opt/containerd`、`/root/{.ssh,.bashrc,.profile}`、`/home/{docker,home,opt}`（系统用户小目录，约 0.3M）、Docker 引擎 + `dcgm-exporter`/`node-exporter`、`gpu8-pcie.service` 与 `hpot.service`。

## 文件

- `clean_out.txt`：03:40 主清理脚本的前后对照输出（BEFORE/AFTER、容器/镜像/deploy/`/tmp` leftover=0、`df`）。
- `s6_out.txt`：最后一个卡死的 `qwen-vision10fps` 容器与 `vllm-sm89:0.33.0` 镜像的移除 + 复查。
- `s8_out.txt`：03:42 最终复查（时间、`nvidia-smi`、监听端口、进程、`docker ps -a`、deploy、`/tmp` 新增）。
- `deep_before.txt`：08:17–08:19 深度清理前盘点（磁盘/目录/Docker/平台组件/端口）。
- `deep_stage1_out.txt`：深度清理阶段①（Docker）②（文件）后复查。
- `deep_stage2_out.txt`：阶段③（`/ai_data`、根下散落、journal、apt、prune）后复查。
- `deep_stage3_out.txt`：阶段④（`/home/ai_node/cs` 24G + 日志截断）后最终复查。
