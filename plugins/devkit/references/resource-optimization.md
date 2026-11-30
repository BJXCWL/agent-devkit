# 本地资源调度与多会话编译测试提速指南

> 目标：在 16 线程 / 32 GB 级别的开发机上同时运行多个 Claude Code 会话与本地编译/测试时，**做到「单会话跑得快、多会话不互踩、前台交互零卡顿、绝不触发磁盘换页雪崩」**。

---

## 1. 为什么多会话编译测试会卡顿？（五大根因与 DevKit 解法）

| 卡顿根因 | 表现 | DevKit 调度解法（`capacity.py`） |
| :--- | :--- | :--- |
| **1. 远程派工与本地编译混抢名额** | `implement`/`evidence` 几乎只等网络 API，却和本地编译抢槽位并白等 15s 缓冲，或被 85% 内存红线挡死 | **三通道隔离**：`remote`（远程派工/查证，高并发 + 2s 缓冲，仅内存 ≥96% 暂缓）与 `normal`（定向构建/单测）、`full`（全量测试/E2E）彻底解耦 |
| **2. 编译进程抢占前台 P-Core** | `tsc` / `vite` / `mvn` / `cargo` 以普通优先级跑满全部性能核，导致 IDE、终端、浏览器明显掉帧卡顿 | **后台优先级降级**：本地 `verify` 默认以 `BELOW_NORMAL` 优先级启动（`DEVKIT_PRIORITY` 可调）——机器空闲仍吃满多核，前台一有操作立刻礼让 |
| **3. 可用内存不足触发换页雪崩** | 剩余可用物理内存 < 2 GB 时再起编译/浏览器 E2E，触发系统疯狂写虚拟内存（Pagefile Thrashing），整机卡死几十秒 | **剩余可用内存硬门槛 + Node/JVM 软限 + 低内存诊断**：实时检测 `avail_gb`；为 Node 自动设 `--max-old-space-size=3072`、为 Maven/Gradle 自动设 `-Xmx2048m` 且关闭常驻 Gradle Daemon（`-Dorg.gradle.daemon=false`）；可用内存 < 4 GB 时 `/devkit:status` 自动列出常驻内存 Top 5 进程，并提供 `worker.sh clean [--apply]` 清理过期状态与排查 |
| **4. 单会话被一刀切锁死单核** | 空闲独占机器时仍被强制 `CARGO_BUILD_JOBS=1` / `CMAKE_BUILD_PARALLEL_LEVEL=1`，单次编译慢 2–3 倍 | **弹性配核（Elastic Budget）**：当前无其他本地构建时给 `2–4` 核全速编译；检测到多会话并发构建时自动收缩为 `1` 核，兼顾单任务速度与多任务稳定性 |
| **5. 多 Worktree 重复冷编译** | 每个 Git worktree 独立冷编依赖树、重复拉包，拖慢编译并吃双倍磁盘 | **自动跨 Worktree 共享构建缓存**：`capacity.py` 通过 `git rev-parse --git-common-dir` 自动将同一主仓库的多个 worktree 指向共享 `CARGO_TARGET_DIR`、`GOCACHE`、`CCACHE_DIR`/`SCCACHE_DIR`、`UV`/`PIP`/`RUFF` 与 `npm`/`yarn` 缓存（默认开启，`DEVKIT_SHARED_CACHE=0` 可关） |

---

## 2. 可调性能环境变量

| 变量 | 默认值 | 说明 |
| :--- | :--- | :--- |
| `DEVKIT_REMOTE_SLOTS` | `max(4, hw_cap × 2)` | 远程模型派工通道（`implement` / `evidence`）并发上限 |
| `DEVKIT_MAX_SLOTS` | 动态计算 | 本地定向构建/测试通道（`normal`）并发上限 |
| `DEVKIT_BUILD_JOBS` | 弹性（空闲 2–4 / 并发 1） | 强制指定单个本地构建任务的并发线程数（注入 `CMAKE`/`CTEST`/`CARGO`/`RAYON`） |
| `DEVKIT_PRIORITY` | `below_normal` | 本地构建/测试进程优先级：`below_normal`（推荐）/ `idle` / `normal` |
| `DEVKIT_MIN_AVAIL_GB` | `1.5` / `2.5` / `3.0` | 本地构建启动所需的最低剩余可用物理内存（GB），防磁盘换页卡死 |
| `DEVKIT_NODE_MEM_MB` | `3072`（全量 `4096`） | 未配置 `NODE_OPTIONS` 时自动附加的 `--max-old-space-size` 上限（MB） |
| `DEVKIT_JVM_MEM_MB` | `2048`（全量 `3072`） | 未配置 `-Xmx` 时自动附加到 `MAVEN_OPTS` / `GRADLE_OPTS` 的堆上限（MB）；Gradle 默认附加 `-Dorg.gradle.daemon=false` 防常驻内存泄漏 |
| `DEVKIT_SHARED_CACHE` | `1`（开启） | 设为 `0` 可关闭跨 Worktree 自动共享构建缓存注入 |
| `XDG_CACHE_HOME` | `~/.cache` | 共享构建缓存根路径（位于 `agent-devkit/` 子目录；旧版 `claude-devkit/` 仍在时沿用） |

---

## 3. 系统级与跨 Worktree 提速清单（配合套件事半功倍）

以下 4 项为本机环境级优化，可让多会话编译与测试再提速 **2–4 倍**：

1. **防杀毒软件实时扫描编译产物（最大隐形提速）**：
   - 将源码工作区根目录、包缓存目录（`pnpm-store` / `.npm` / `.m2` / `.cargo` / `.gradle`）以及构建输出目录（`node_modules`、`target`、`dist`、`.next`）加入系统安全中心实时扫描排除列表，避免每生成一个临时 `.o` / `.js` 文件就被同步拦截扫描。
2. **多 Worktree 共享构建缓存（避免每个会话重复冷编译）**：
   - **Node / Frontend**：优先用 `pnpm`（硬链接全局 store，多 worktree 创建 `node_modules` 仅需几秒且不翻倍占磁盘）；开启 `tsconfig.json` 的 `"incremental": true`。
   - **Rust**：设置全局共享 `CARGO_TARGET_DIR`（配合 `sccache`），避免每个 worktree 重新编译整棵依赖树。
   - **Java / Maven / Gradle**：开启 Maven 守护进程（`mvnd`）或 Gradle 构建缓存（`org.gradle.caching=true`），并限制 JVM 堆上限（如 `-Xmx2g`）防多进程挤爆 32 GB 内存。
   - **Playwright E2E**：复用工作树内已启动的 dev/preview 服务（`reuseExistingServer: true`），浏览器二进制共享全局缓存目录。
3. **开发期坚持「定向验证优先，全量验证收尾」**：
   - 日常迭代只跑受改动影响的模块单测与 `tsc --noEmit`；全量测试与全量 E2E 仅在交付前跑一次（自动进独立 `full` 通道）。
4. **控制常驻内存大户**：
   - 当 `/devkit:status` 提示剩余可用内存持续低于 `3 GB` 时，优先清理闲置的旧 dev server、无用浏览器标签页或已结束任务的 worktree 后台进程，并养成单任务验收后 `/clear` 的习惯。
