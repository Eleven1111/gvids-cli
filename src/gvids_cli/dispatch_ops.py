"""Unified operation dispatcher routing between `http` and `ego` profile backends."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from gvids_cli.client import GvidsHttpClient
from gvids_cli.ego_transport import (
    ego_create_blank_video,
    ego_detect_account,
    ego_export_video,
    ego_generate_action,
    ego_get_transcript,
    ego_get_video_info,
    ego_list_presets,
    ego_list_videos,
)
from gvids_cli.ops_genai import (
    create_from_source,
    generate_ai_video,
    generate_avatar,
    generate_voiceover,
)
from gvids_cli.ops_read import (
    create_blank_video,
    export_video,
    get_quota_summary,
    get_transcript,
    get_video_info,
    list_presets,
    list_videos,
)
from gvids_cli.session import load_session


def op_auth_status(profile: str | None) -> dict[str, Any]:
    sess = load_session(profile)
    if sess.backend == "ego":
        info = ego_detect_account(target_email=sess.email, max_authuser=max(4, sess.authuser + 1))
        return {
            "profile": sess.profile,
            "backend": "ego",
            **info,
        }
    with GvidsHttpClient(sess) as client:
        boot = client.fetch_home_bootstrap(force=True)
        return {
            "profile": sess.profile,
            "backend": "http",
            "email": boot.email or sess.email,
            "ouid": boot.ouid or sess.ouid,
            "authuser": sess.authuser,
            "has_token": bool(boot.token),
            "has_server_token": bool(boot.server_token),
        }


def op_list_videos(profile: str | None, *, limit: int = 25, query: str | None = None) -> list[dict[str, Any]]:
    sess = load_session(profile)
    if sess.backend == "ego":
        return ego_list_videos(authuser=sess.authuser, limit=limit, query=query)
    with GvidsHttpClient(sess) as client:
        return list_videos(client, limit=limit, query=query)


def op_create_blank(profile: str | None) -> dict[str, Any]:
    sess = load_session(profile)
    if sess.backend == "ego":
        return ego_create_blank_video(authuser=sess.authuser)
    with GvidsHttpClient(sess) as client:
        return create_blank_video(client)


def op_get_info(profile: str | None, doc_id: str) -> dict[str, Any]:
    sess = load_session(profile)
    if sess.backend == "ego":
        return ego_get_video_info(doc_id=doc_id, authuser=sess.authuser)
    with GvidsHttpClient(sess) as client:
        return get_video_info(client, doc_id)


def op_get_quota(profile: str | None, *, doc_id: str | None = None, bucket: str = "overview") -> dict[str, Any]:
    sess = load_session(profile)
    if sess.backend == "ego":
        return {
            "backend": "ego",
            "bucket": bucket,
            "email": sess.email,
            "note": "Quota summary requires clients6 SAPISIDHASH (`http` backend) or opening an AI panel in ego-browser.",
        }
    with GvidsHttpClient(sess) as client:
        return get_quota_summary(client, doc_id=doc_id, bucket=bucket)


def op_get_transcript(profile: str | None, doc_id: str, *, media_id: str) -> dict[str, Any]:
    sess = load_session(profile)
    if sess.backend == "ego":
        return ego_get_transcript(doc_id=doc_id, media_id=media_id, authuser=sess.authuser)
    with GvidsHttpClient(sess) as client:
        return get_transcript(client, doc_id, media_id=media_id)


def op_list_presets(profile: str | None, doc_id: str) -> dict[str, Any]:
    sess = load_session(profile)
    if sess.backend == "ego":
        return ego_list_presets(doc_id=doc_id, authuser=sess.authuser)
    with GvidsHttpClient(sess) as client:
        return list_presets(client, doc_id)


def op_export_video(
    profile: str | None,
    doc_id: str,
    *,
    output_format: str = "mp4",
    out_path: str | Path | None = None,
    poll_interval: float = 5.0,
    max_polls: int = 180,
    no_wait: bool = False,
) -> dict[str, Any]:
    sess = load_session(profile)
    if sess.backend == "ego":
        return ego_export_video(
            doc_id=doc_id,
            authuser=sess.authuser,
            output_format=output_format,
            out_path=out_path,
            poll_interval=poll_interval,
            max_polls=min(max_polls, 60),
            no_wait=no_wait,
        )
    with GvidsHttpClient(sess, timeout=60.0) as client:
        return export_video(
            client,
            doc_id,
            output_format=output_format,
            out_path=out_path,
            poll_interval=poll_interval,
            max_polls=max_polls,
            no_wait=no_wait,
        )


def op_generate_video(
    profile: str | None,
    *,
    doc_id: str,
    prompt: str,
    mode: str = "create",
    headless: bool = True,
    dry_run: bool = False,
    no_spend: bool = False,
) -> dict[str, Any]:
    if dry_run:
        return generate_ai_video(
            profile=profile, doc_id=doc_id, prompt=prompt, mode=mode, dry_run=True, no_spend=no_spend
        )
    sess = load_session(profile)
    if sess.backend == "ego":
        return ego_generate_action(
            action="generate_ai_video",
            doc_id=doc_id,
            authuser=sess.authuser,
            prompt=prompt,
            mode=mode,
            dry_run=dry_run,
            no_spend=no_spend,
        )
    return generate_ai_video(
        profile=profile, doc_id=doc_id, prompt=prompt, mode=mode, headless=headless, dry_run=dry_run, no_spend=no_spend
    )


def op_generate_avatar(
    profile: str | None,
    *,
    doc_id: str,
    script: str,
    scope: str = "current",
    headless: bool = True,
    dry_run: bool = False,
    no_spend: bool = False,
) -> dict[str, Any]:
    if dry_run:
        return generate_avatar(
            profile=profile, doc_id=doc_id, script=script, scope=scope, dry_run=True, no_spend=no_spend
        )
    sess = load_session(profile)
    if sess.backend == "ego":
        return ego_generate_action(
            action="generate_avatar",
            doc_id=doc_id,
            authuser=sess.authuser,
            script_text=script,
            scope=scope,
            dry_run=dry_run,
            no_spend=no_spend,
        )
    return generate_avatar(
        profile=profile, doc_id=doc_id, script=script, scope=scope, headless=headless, dry_run=dry_run, no_spend=no_spend
    )


def op_generate_voiceover(
    profile: str | None,
    *,
    doc_id: str,
    script: str,
    scope: str = "current",
    headless: bool = True,
    dry_run: bool = False,
    no_spend: bool = False,
) -> dict[str, Any]:
    if dry_run:
        return generate_voiceover(
            profile=profile, doc_id=doc_id, script=script, scope=scope, dry_run=True, no_spend=no_spend
        )
    sess = load_session(profile)
    if sess.backend == "ego":
        return ego_generate_action(
            action="generate_voiceover",
            doc_id=doc_id,
            authuser=sess.authuser,
            script_text=script,
            scope=scope,
            dry_run=dry_run,
            no_spend=no_spend,
        )
    return generate_voiceover(
        profile=profile, doc_id=doc_id, script=script, scope=scope, headless=headless, dry_run=dry_run, no_spend=no_spend
    )


def op_create_from_source(
    profile: str | None,
    *,
    source_type: str,
    prompt: str = "",
    dry_run: bool = False,
    no_spend: bool = False,
) -> dict[str, Any]:
    if dry_run:
        return create_from_source(
            profile=profile, source_type=source_type, prompt=prompt, dry_run=True, no_spend=no_spend
        )
    sess = load_session(profile)
    if sess.backend == "ego":
        return ego_generate_action(
            action=f"create_from_{source_type.lower().strip()}",
            authuser=sess.authuser,
            prompt=prompt,
            dry_run=dry_run,
            no_spend=no_spend,
        )
    return create_from_source(
        profile=profile, source_type=source_type, prompt=prompt, dry_run=dry_run, no_spend=no_spend
    )
