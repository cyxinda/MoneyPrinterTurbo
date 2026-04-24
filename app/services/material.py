import os
import random
import re
import threading
from typing import List
from urllib.parse import urlencode

import jieba
import requests
from loguru import logger
from moviepy.video.io.VideoFileClip import VideoFileClip

from app.config import config
from app.models.schema import MaterialInfo, VideoAspect, VideoConcatMode
from app.utils import utils

# Thread-safe counter for API key rotation
_api_key_counter = 0
_api_key_lock = threading.Lock()


def get_api_key(cfg_key: str):
    api_keys = config.app.get(cfg_key)
    if not api_keys:
        raise ValueError(
            f"\n\n##### {cfg_key} is not set #####\n\nPlease set it in the config.toml file: {config.config_file}\n\n"
            f"{utils.to_json(config.app)}"
        )

    # if only one key is provided, return it
    if isinstance(api_keys, str):
        return api_keys

    global _api_key_counter
    with _api_key_lock:
        _api_key_counter += 1
        return api_keys[_api_key_counter % len(api_keys)]


def search_videos_pexels(
    search_term: str,
    minimum_duration: int,
    video_aspect: VideoAspect = VideoAspect.portrait,
) -> List[MaterialInfo]:
    aspect = VideoAspect(video_aspect)
    video_orientation = aspect.name
    video_width, video_height = aspect.to_resolution()
    api_key = get_api_key("pexels_api_keys")
    headers = {
        "Authorization": api_key,
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36",
    }
    # Build URL
    params = {"query": search_term, "per_page": 20, "orientation": video_orientation}
    query_url = f"https://api.pexels.com/videos/search?{urlencode(params)}"
    logger.info(f"searching videos: {query_url}, with proxies: {config.proxy}")

    try:
        r = requests.get(
            query_url,
            headers=headers,
            proxies=config.proxy,
            verify=False,
            timeout=(30, 60),
        )
        response = r.json()
        video_items = []
        if "videos" not in response:
            logger.error(f"search videos failed: {response}")
            return video_items
        videos = response["videos"]
        # loop through each video in the result
        for v in videos:
            duration = v["duration"]
            # check if video has desired minimum duration
            if duration < minimum_duration:
                continue
            video_files = v["video_files"]
            # loop through each url to determine the best quality
            for video in video_files:
                w = int(video["width"])
                h = int(video["height"])
                if w == video_width and h == video_height:
                    item = MaterialInfo()
                    item.provider = "pexels"
                    item.url = video["link"]
                    item.duration = duration
                    video_items.append(item)
                    break
        return video_items
    except Exception as e:
        logger.error(f"search videos failed: {str(e)}")

    return []


def search_videos_pixabay(
    search_term: str,
    minimum_duration: int,
    video_aspect: VideoAspect = VideoAspect.portrait,
) -> List[MaterialInfo]:
    aspect = VideoAspect(video_aspect)

    video_width, video_height = aspect.to_resolution()

    api_key = get_api_key("pixabay_api_keys")
    # Build URL
    params = {
        "q": search_term,
        "video_type": "all",  # Accepted values: "all", "film", "animation"
        "per_page": 50,
        "key": api_key,
    }
    query_url = f"https://pixabay.com/api/videos/?{urlencode(params)}"
    logger.info(f"searching videos: {query_url}, with proxies: {config.proxy}")

    try:
        r = requests.get(
            query_url, proxies=config.proxy, verify=False, timeout=(30, 60)
        )
        response = r.json()
        video_items = []
        if "hits" not in response:
            logger.error(f"search videos failed: {response}")
            return video_items
        videos = response["hits"]
        # loop through each video in the result
        for v in videos:
            duration = v["duration"]
            # check if video has desired minimum duration
            if duration < minimum_duration:
                continue
            video_files = v["videos"]
            # loop through each url to determine the best quality
            for video_type in video_files:
                video = video_files[video_type]
                w = int(video["width"])
                # h = int(video["height"])
                if w >= video_width:
                    item = MaterialInfo()
                    item.provider = "pixabay"
                    item.url = video["url"]
                    item.duration = duration
                    video_items.append(item)
                    break
        return video_items
    except Exception as e:
        logger.error(f"search videos failed: {str(e)}")

    return []


def _calc_filename_score(filename: str, search_term: str, word_segmentation: bool = True) -> int:
    filename_lower = filename.lower()
    term_lower = search_term.lower()

    if term_lower in filename_lower:
        return 100

    if not word_segmentation:
        keywords = [k.strip() for k in re.split(r"[,，\s]+", term_lower) if k.strip()]
        if not keywords:
            return 0
        if len(keywords) == 1:
            return 0
        matches = sum(1 for k in keywords if k in filename_lower)
        return matches if matches == len(keywords) else 0

    filename_tokens = set(re.findall(r"[a-z0-9]+", filename_lower))
    term_tokens = re.findall(r"[a-z0-9]+", term_lower)

    cjk_filename = re.findall(r"[\u4e00-\u9fff]+", filename_lower)
    if cjk_filename:
        for chunk in cjk_filename:
            for word in jieba.lcut(chunk):
                word = word.strip()
                if word:
                    filename_tokens.add(word)

    cjk_term = re.findall(r"[\u4e00-\u9fff]+", term_lower)
    if cjk_term:
        for chunk in cjk_term:
            for word in jieba.lcut(chunk):
                word = word.strip()
                if word:
                    term_tokens.append(word)

    if not term_tokens:
        return 0

    matches = sum(1 for t in term_tokens if t in filename_tokens)
    threshold = max(1, len(term_tokens) // 2)
    return matches if matches >= threshold else 0


def search_videos_local_dir(
    search_term: str,
    minimum_duration: int,
    video_aspect: VideoAspect = VideoAspect.portrait,
    word_segmentation: bool = True,
) -> List[MaterialInfo]:
    library_dir = config.app.get("local_video_library_dir", "").strip()
    if not library_dir or not os.path.isdir(library_dir):
        logger.warning(
            f"local video library directory not configured or not found: {library_dir}"
        )
        return []

    aspect = VideoAspect(video_aspect)
    video_width, video_height = aspect.to_resolution()

    video_extensions = {".mp4", ".mov", ".avi", ".flv", ".mkv", ".webm"}
    scored_items = []

    logger.info(f"searching local video library: {library_dir}")
    logger.info(f"  search_term: \"{search_term}\"")
    logger.info(f"  filters: min_duration={minimum_duration}s, resolution={video_width}x{video_height}")

    for root, dirs, files in os.walk(library_dir):
        for file in files:
            file_lower = file.lower()
            ext = os.path.splitext(file_lower)[1]
            if ext not in video_extensions:
                continue

            score = _calc_filename_score(file, search_term, word_segmentation)
            if score <= 0:
                continue

            file_path = os.path.join(root, file)

            try:
                clip = VideoFileClip(file_path)
                duration = clip.duration
                w, h = clip.size
                clip.close()
            except Exception as e:
                logger.warning(f"skip unreadable video: {file_path}, error: {str(e)}")
                continue

            if duration < minimum_duration:
                logger.debug(f"skip {file_path}: duration {duration:.1f}s < {minimum_duration}s")
                continue

            if w < 480 or h < 480:
                logger.debug(
                    f"skip {file_path}: resolution {w}x{h} too low, minimum 480x480 required"
                )
                continue

            target_ratio = video_width / video_height
            clip_ratio = w / h
            if abs(clip_ratio - target_ratio) > 0.05:
                logger.debug(
                    f"skip {file_path}: aspect ratio {w}/{h}={clip_ratio:.3f} != target {video_width}/{video_height}={target_ratio:.3f}"
                )
                continue

            logger.info(f"matched: {file_path} ({w}x{h}, {duration:.1f}s), score={score}")

            item = MaterialInfo()
            item.provider = "local_dir"
            item.url = file_path
            item.duration = int(duration)
            scored_items.append((score, item))

    scored_items.sort(key=lambda x: x[0], reverse=True)
    matched_items = [item for _, item in scored_items]
    logger.info(f"found {len(matched_items)} videos for \"{search_term}\" in local library")
    return matched_items


def save_video(video_url: str, save_dir: str = "") -> str:
    if not save_dir:
        save_dir = utils.storage_dir("cache_videos")

    if not os.path.exists(save_dir):
        os.makedirs(save_dir)

    url_without_query = video_url.split("?")[0]
    url_hash = utils.md5(url_without_query)
    video_id = f"vid-{url_hash}"
    video_path = f"{save_dir}/{video_id}.mp4"

    # if video already exists, return the path
    if os.path.exists(video_path) and os.path.getsize(video_path) > 0:
        logger.info(f"video already exists: {video_path}")
        return video_path

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36"
    }

    # if video does not exist, download it
    with open(video_path, "wb") as f:
        f.write(
            requests.get(
                video_url,
                headers=headers,
                proxies=config.proxy,
                verify=False,
                timeout=(60, 240),
            ).content
        )

    if os.path.exists(video_path) and os.path.getsize(video_path) > 0:
        clip = None
        try:
            clip = VideoFileClip(video_path)
            duration = clip.duration
            fps = clip.fps
            if duration > 0 and fps > 0:
                return video_path
        except Exception as e:
            logger.warning(f"invalid video file: {video_path} => {str(e)}")
            try:
                os.remove(video_path)
            except Exception:
                pass
        finally:
            if clip is not None:
                try:
                    clip.close()
                except Exception:
                    pass
    return ""


def download_videos(
    task_id: str,
    search_terms: List[str],
    source: str = "pexels",
    video_aspect: VideoAspect = VideoAspect.portrait,
    video_contact_mode: VideoConcatMode = VideoConcatMode.random,
    audio_duration: float = 0.0,
    max_clip_duration: int = 5,
) -> List[str]:
    valid_video_items = []
    valid_video_urls = []
    found_duration = 0.0
    search_videos = search_videos_pexels
    if source == "pixabay":
        search_videos = search_videos_pixabay

    for search_term in search_terms:
        video_items = search_videos(
            search_term=search_term,
            minimum_duration=max_clip_duration,
            video_aspect=video_aspect,
        )
        logger.info(f"found {len(video_items)} videos for '{search_term}'")

        for item in video_items:
            if item.url not in valid_video_urls:
                valid_video_items.append(item)
                valid_video_urls.append(item.url)
                found_duration += item.duration

    logger.info(
        f"found total videos: {len(valid_video_items)}, required duration: {audio_duration} seconds, found duration: {found_duration} seconds"
    )
    video_paths = []

    material_directory = config.app.get("material_directory", "").strip()
    if material_directory == "task":
        material_directory = utils.task_dir(task_id)
    elif material_directory and not os.path.isdir(material_directory):
        material_directory = ""

    if video_contact_mode.value == VideoConcatMode.random.value:
        random.shuffle(valid_video_items)

    total_duration = 0.0
    for item in valid_video_items:
        try:
            logger.info(f"downloading video: {item.url}")
            saved_video_path = save_video(
                video_url=item.url, save_dir=material_directory
            )
            if saved_video_path:
                logger.info(f"video saved: {saved_video_path}")
                video_paths.append(saved_video_path)
                seconds = min(max_clip_duration, item.duration)
                total_duration += seconds
                if total_duration > audio_duration:
                    logger.info(
                        f"total duration of downloaded videos: {total_duration} seconds, skip downloading more"
                    )
                    break
        except Exception as e:
            logger.error(f"failed to download video: {utils.to_json(item)} => {str(e)}")
    logger.success(f"downloaded {len(video_paths)} videos")
    return video_paths


if __name__ == "__main__":
    download_videos(
        "test123", ["Money Exchange Medium"], audio_duration=100, source="pixabay"
    )
