# MoneyPrinterTurbo 项目总结

---

## 一、项目概述

**MoneyPrinterTurbo** 是一个**短视频自动生成系统**，只需输入一个视频主题（如"春天的花海"），即可全自动完成以下全流程：

- AI 生成视频脚本（通过 LLM）
- 自动搜索/下载视频素材（Pexels/Pixabay/本地目录/抖音/小红书等）
- AI 语音合成配音（Edge TTS / Azure TTS / SiliconFlow / Gemini）
- 自动生成字幕（Edge TTS 词边界 / Whisper ASR）
- 背景音乐混音（随机或自定义）
- 输出高清短视频（1080×1920 竖屏 或 1920×1080 横屏）
- 可选自动发布到 TikTok / Instagram

---

## 二、系统架构

```
┌─────────────────────────────────────────────────────────────────────────┐
│                        MoneyPrinterTurbo                                 │
│                                                                          │
│  ┌──────────────────────┐     ┌─────────────────────────────┐           │
│  │   Web UI (Streamlit) │     │   REST API (FastAPI)        │           │
│  │   port: 8501         │◄────►   port: 8090                │           │
│  │   webui/Main.py      │     │   main.py -> app/asgi.py     │           │
│  └──────────┬───────────┘     └──────────────┬──────────────┘           │
│             │                                │                           │
│             ▼                                ▼                           │
│  ┌───────────────────────────────────────────────────────────────────┐  │
│  │                     app/router.py                                 │  │
│  │               /api/v1 路由聚合                                     │  │
│  └──────────┬──────────────────────┬────────────────────┬───────────┘  │
│             │                      │                    │               │
│             ▼                      ▼                    ▼               │
│  ┌──────────────┐    ┌─────────────────┐    ┌──────────────────────┐   │
│  │controllers/  │    │   models/       │    │    services/         │   │
│  │  ping.py     │    │   schema.py     │    │    task.py (核心编排) │   │
│  │  v1/         │    │   const.py      │    │    llm.py            │   │
│  │    video.py  │    │   exception.py  │    │    voice.py          │   │
│  │    llm.py    │    │                 │    │    material.py       │   │
│  │  manager/    │    │                 │    │    video.py          │   │
│  │    base.py   │    │                 │    │    subtitle.py       │   │
│  │    memory.py │    │                 │    │    state.py          │   │
│  │    redis.py  │    │                 │    │    upload_post.py    │   │
│  └──────────────┘    └─────────────────┘    └──────────────────────┘   │
│                                                                          │
│  ┌───────────────────────────────────────────────────────────────────┐  │
│  │                    app/config/config.py                             │  │
│  │                    config.toml 配置文件                              │  │
│  └───────────────────────────────────────────────────────────────────┘  │
│                                                                          │
│  ┌────────────┐  ┌────────────┐  ┌────────────────┐  ┌──────────────┐  │
│  │ resource/  │  │ storage/   │  │  docs/         │  │  test/       │  │
│  │  fonts/    │  │  tasks/    │  │  README.md     │  │  单元测试     │  │
│  │  songs/    │  │  temp/     │  │  screenshots   │  │              │  │
│  │  public/   │  │  cache/    │  └────────────────┘  └──────────────┘  │
│  └────────────┘  └────────────┘                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

### 设计模式：MVC 架构

| 层级 | 目录 | 职责 |
|------|------|------|
| **Model** | `app/models/` | 数据模型、请求/响应 Schema、枚举常量 |
| **View** | `webui/` | Streamlit 前端界面 |
| **Controller** | `app/controllers/` | API 路由处理、请求校验 |
| **Service** | `app/services/` | 核心业务逻辑（LLM/TTS/视频处理等） |
| **Config** | `app/config/` | TOML 配置加载与热重载 |

### 双入口模式

```
启动方式 1: python main.py            -> FastAPI 服务 (API + Swagger Docs)
启动方式 2: streamlit run webui/Main.py -> Streamlit Web UI
```

---

## 三、视频生成全流程管线

```
                      end-to-end 视频生成流程
                     app/services/task.py :: start()

  [用户输入]
    video_subject / video_script / video_terms
    voice_name / bgm_name / subtitle settings / aspect ratio

  +---------+    +---------+    +----------+    +-----------+
  | Step 1  |    | Step 2  |    |  Step 3  |    |  Step 4   |
  | 生成脚本 |--> | 生成搜索 |--> | 生成配音 |--> | 生成字幕  |
  |         |    | 关键词  |    |  (TTS)   |    | (SRT)     |
  +---------+    +---------+    +----------+    +-----------+
       |              |              |                |
       v              v              v                v
  llm.generate_  llm.generate_  voice.tts()    edge create_subtitle()
  script()        terms()                      OR whisper create()

       +----------------------------------------------+
       |              Step 5: 获取视频素材              |
       |                                              |
       |  +----------+  +----------+  +-----------+   |
       |  | Pexels   |  | Pixabay  |  | 本地目录   |   |
       |  | API下载  |  | API下载  |  | 搜索匹配   |   |
       |  +----------+  +----------+  +-----------+   |
       |           (douyin/bilibili/xiaohongshu)      |
       +----------------------+-----------------------+
                              v
       +----------------------------------------------+
       |              Step 6: 拼接视频                  |
       |                                              |
       |  视频裁剪片段 -> 随机排序 -> 转场特效           |
       |  (FadeIn/FadeOut/SlideIn/SlideOut/Shuffle)   |
       |  ffmpeg concat demuxer 合并                   |
       |  总时长不足时自动循环素材                       |
       +----------------------+-----------------------+
                              v
       +----------------------------------------------+
       |              Step 7: 渲染最终视频              |
       |                                              |
       |  视频画面 + 语音配音 + 字幕叠加 + 背景音乐     |
       |  编码器: h264_nvenc / libx264 / hevc_nvenc    |
       |  输出: final-{n}.mp4                          |
       +----------------------+-----------------------+
                              v
       +----------------------------------------------+
       |    Step 8 (可选): 跨平台发布                   |
       |    TikTok / Instagram (via upload-post.com)   |
       +----------------------------------------------+
```

### 可中途停止的分步管线

`stop_at` 参数允许在任意阶段停止，返回中间产物：

```
stop_at="script"     -> 仅生成脚本
stop_at="terms"      -> 生成脚本 + 搜索词
stop_at="audio"      -> 生成脚本 + 搜索词 + 配音音频
stop_at="subtitle"   -> 生成脚本 + 搜索词 + 配音 + 字幕
stop_at="materials"  -> 生成脚本 + 搜索词 + 配音 + 字幕 + 视频素材
stop_at="video"      -> 完整视频 (默认)
```

对应的 API 端点：
- `POST /api/v1/videos` -> 完整视频（stop_at="video"）
- `POST /api/v1/audio` -> 仅音频
- `POST /api/v1/subtitle` -> 仅字幕

---

## 四、核心能力矩阵

### 1. LLM 多供应商支持（脚本生成 + 搜索词生成）

| 供应商 | 默认模型 | 配置键 |
|--------|----------|--------|
| OpenAI | gpt-4o-mini | openai_api_key |
| DeepSeek | deepseek-reasoner | deepseek_api_key (支持思考模式) |
| Moonshot | moonshot-v1-8k | moonshot_api_key |
| Azure OpenAI | gpt-35-turbo | azure_api_key |
| Gemini | gemini-2.5-flash | gemini_api_key |
| Qwen (通义千问) | qwen-max | qwen_api_key |
| Ollama | (本地) | ollama_base_url |
| OneAPI | (聚合) | oneapi_api_key |
| G4F | gpt-3.5-turbo | 无需 Key (免费) |
| MiniMax | (自选) | minimax_api_key |
| ModelScope | Qwen/Qwen3-32B | modelscope_api_key |
| Pollinations | openai-fast | 无需 Key (免费) |
| 文心一言 | (自选) | ernie_api_key + secret_key |
| Cloudflare | (自选) | cloudflare_api_key |

LLM 用于生成两类内容：
- **视频脚本**：根据主题生成若干段落的旁白文案
- **搜索关键词**：根据脚本生成用于搜索视频素材的关键词（支持双语混合）

### 2. TTS 多引擎语音合成

```
语音引擎:
  Edge TTS (默认, 免费)     -> 支持词边界时间戳 -> 精确字幕
  Azure TTS v1 / v2         -> 高质量 + SSML
  SiliconFlow TTS           -> 高质量中文
  Google Gemini TTS         -> 多语言
```

支持语速调节（voice_rate）、音量调节（voice_volume）

### 3. 视频素材来源

| 视频来源 (video_source) | 说明 |
|------------------------|------|
| `pexels` | Pexels API 搜索下载 (需 API Key) |
| `pixabay` | Pixabay API 搜索下载 (需 API Key) |
| `local_dir` | 本地视频库按文件名关键词匹配 |
| `local` | 用户自定义上传视频文件 |
| `douyin` | 抖音素材 |
| `bilibili` | B 站素材 |
| `xiaohongshu` | 小红书素材 |

### 4. 字幕生成

```
字幕模式:
  Edge TTS 词边界  -> 从 TTS 结果直接提取（默认、精确）
  Whisper ASR     -> 从音频中语音识别（fallback 方案，需下载模型）
    -> 模型: large-v3 / 设备: CPU/CUDA / 量化: int8/float16
  Levenshtein 校正 -> 用原始脚本校正 ASR 识别错误
```

### 5. 视频参数配置

```
视频规格:
  画面比例: 9:16 (竖屏/抖音) / 16:9 (横屏/西瓜) / 1:1 (方形)
  分辨率:  1080x1920 / 1920x1080 / 1080x1080
  编码器:  libx264 / h264_nvenc (GPU) / hevc_nvenc / h264_amf
  转场特效: FadeIn / FadeOut / SlideIn / SlideOut / Shuffle / None
  片段时长: 可配置 (默认 5 秒)
  同时生成: 支持一次生成多个视频 (video_count)
  字幕样式: 字体 / 字号 / 颜色 / 描边 / 位置 (上/中/下/自定义)

音频:
  语音: 选择声音 (如 zh-CN-XiaoxiaoNeural-Female)
  语速: 0.5~2.0x 可调
  背景音乐: 随机 / 指定 / 无声
  音量: 语音 + BGM 独立控制
```

### 6. 任务管理与并发

```
任务队列:
  内存模式 (InMemoryTaskManager)  -> Python queue.Queue
  Redis 模式 (RedisTaskManager)   -> Redis List (持久化)
  并发控制: max_concurrent_tasks (默认 5)

任务状态:
  TASK_STATE_PROCESSING = 4  (处理中)
  TASK_STATE_COMPLETE   = 1  (已完成)
  TASK_STATE_FAILED     = -1 (失败)
```

---

## 五、API 端点一览

```
REST API (前缀: /api/v1)

视频任务:
  POST   /api/v1/videos          -> 创建完整视频生成任务
  POST   /api/v1/audio           -> 仅生成配音音频
  POST   /api/v1/subtitle        -> 仅生成字幕

任务管理:
  GET    /api/v1/tasks           -> 查询所有任务列表 (分页)
  GET    /api/v1/tasks/{id}      -> 查询单个任务状态 + 结果
  DELETE /api/v1/tasks/{id}      -> 删除任务及其文件

LLM 辅助:
  POST   /api/v1/script          -> 仅生成脚本 (不启动视频任务)
  POST   /api/v1/terms           -> 仅生成搜索词 (不启动视频任务)

资源管理:
  GET    /api/v1/musics          -> 列出背景音乐文件
  POST   /api/v1/musics          -> 上传背景音乐文件
  DELETE /api/v1/musics/{name}   -> 删除背景音乐文件
  GET    /api/v1/materials       -> 列出视频素材文件
  POST   /api/v1/materials       -> 上传视频素材文件

工具:
  GET    /ping                   -> 健康检查
  GET    /api/v1/voices          -> 查询可用语音列表
```

---

## 六、文件输出结构

每个视频任务在 `storage/tasks/{task_id}/` 下生成：

```
storage/tasks/{task_id}/
├── script.json           # 脚本 + 搜索词 + 参数 (JSON)
├── audio.mp3             # 配音音频
├── subtitle.srt          # 字幕文件
├── combined-1.mp4        # 拼接后的视频（无字幕/配音）
├── final-1.mp4           # 最终成品视频（含配音+字幕+BGM）
├── combined-2.mp4        # (若 video_count > 1)
├── final-2.mp4
└── ...
```

---

## 七、Docker 部署架构

```
docker-compose.yml
+---------------------+       +---------------------+
|  service: webui     |       |  service: api       |
|  port: 8501         |------>|  port: 8080         |
|  streamlit run      |       |  uvicorn main:app   |
|  webui/Main.py      |       |  fastapi backend    |
+---------------------+       +---------------------+
        |                              |
        +----------+-------------------+
                   v
        +---------------------+
        |     Redis (可选)     |
        |  任务队列 + 状态存储  |
        +---------------------+
```

`Dockerfile.gpu` 包含 CUDA + `h264_nvenc` 支持（GPU 加速编码）。

---

## 八、技术栈

| 类别 | 技术 |
|------|------|
| 后端框架 | FastAPI (Python) |
| 前端 UI | Streamlit |
| LLM 接入 | OpenAI SDK / Google Generative AI / DashScope / G4F / Requests |
| 语音合成 | edge-tts / azure-cognitiveservices-speech / SiliconFlow API |
| 视频处理 | FFmpeg (subprocess) |
| 字幕 | Whisper (faster-whisper) / edge-tts SubMaker |
| 状态存储 | 内存 / Redis |
| 容器化 | Docker + Docker Compose |
| 包管理 | uv / pip |

---

## 九、项目总结

### 一句话概括

> **输入一个主题，全自动输出一条带配音、字幕、BGM 的短视频。**

### 核心优势

1. **全自动化**：从文案到成片无需人工干预
2. **多 LLM 支持**：14+ 种 LLM 供应商自由切换
3. **多 TTS 引擎**：多种语音合成方案
4. **多视频源**：API 下载 + 本地库 + 用户上传
5. **灵活可控**：分步管线、丰富参数、可中途停止
6. **可扩展**：MVC 架构、插件化供应商、跨平台发布

### 典型使用场景

- 短视频自媒体批量内容生产
- 知识科普类短视频制作
- 营销广告视频快速生成
- 多语言国际化内容运营
