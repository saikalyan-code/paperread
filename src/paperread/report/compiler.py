from __future__ import annotations

from paperread.models.schemas import Asset, PaperDocument, ReportSection, ReportSectionId

_CANONICAL_TO_REPORT: dict[str, ReportSectionId] = {
    "abstract": ReportSectionId.INTRO,
    "introduction": ReportSectionId.INTRO,
    "preamble": ReportSectionId.INTRO,
    "related_work": ReportSectionId.LIT_REVIEW,
    "methods": ReportSectionId.METHOD,
    "datasets": ReportSectionId.DATASETS,
    "experiments": ReportSectionId.EXPERIMENTS,
    "results": ReportSectionId.RESULTS,
    "discussion": ReportSectionId.CONCLUSION,
    "limitations": ReportSectionId.LIMITATIONS,
}

_TYPE_DEFAULT: dict[str, ReportSectionId] = {
    "figure": ReportSectionId.RESULTS,
    "table": ReportSectionId.EXPERIMENTS,
    "pseudocode": ReportSectionId.METHOD,
    "equation_image": ReportSectionId.METHOD,
}


def _target_section(asset: Asset) -> ReportSectionId:
    if asset.section_hint and asset.section_hint in _CANONICAL_TO_REPORT:
        return _CANONICAL_TO_REPORT[asset.section_hint]
    return _TYPE_DEFAULT.get(asset.asset_type, ReportSectionId.RESULTS)


def attach_assets_to_sections(document: PaperDocument, sections: list[ReportSection]) -> list[ReportSection]:
    """Place extracted figures/pseudocode into the matching report sections (a–j)."""
    if not document.assets:
        return sections

    by_id = {s.section_id: s for s in sections}
    filenames_by_section: dict[ReportSectionId, list[str]] = {s.section_id: list(s.assets) for s in sections}

    for asset in document.assets:
        if asset.asset_type == "figure":
            continue
        target = _target_section(asset)
        if target not in filenames_by_section:
            filenames_by_section[target] = []
        if asset.filename not in filenames_by_section[target]:
            filenames_by_section[target].append(asset.filename)

    updated: list[ReportSection] = []
    for section in sections:
        updated.append(
            section.model_copy(update={"assets": filenames_by_section.get(section.section_id, section.assets)})
        )
    return updated


def persist_report_snapshot(document: PaperDocument, sections_dict: dict[str, ReportSection]) -> None:
    """Write report.md/json with whatever sections are done so far."""
    from paperread.storage.files import file_storage

    ordered_ids = [
        sid for sid in ReportSectionId if sid.value in sections_dict and sid != ReportSectionId.ASSETS
    ]
    sections = [sections_dict[sid.value] for sid in ordered_ids]
    sections = attach_assets_to_sections(document, sections)
    markdown = compile_report(document, sections)
    file_storage.save_report(document.paper_id, markdown, sections)


def compile_report(document: PaperDocument, sections: list[ReportSection]) -> str:
    asset_by_filename = {a.filename: a for a in document.assets}

    lines = [
        "# Research Paper Analysis Report",
        "",
        f"**Paper ID:** {document.paper_id}",
    ]
    if document.title:
        lines.extend(["", f"## {document.title}", ""])
    lines.extend(["", "---", ""])

    for section in sections:
        lines.append(f"## {section.section_id.value.upper()}) {section.title}")
        lines.append("")
        lines.append(section.content)
        if section.assets:
            lines.append("")
            lines.append("### Figures and Assets")
            for filename in section.assets:
                asset = asset_by_filename.get(filename)
                if asset:
                    lines.append(_format_asset(document.paper_id, asset))
                else:
                    lines.append(f"![{filename}](/papers/{document.paper_id}/assets/{filename})")
                lines.append("")
        lines.append("---")
        lines.append("")

    return "\n".join(lines)


def _format_asset(paper_id: str, asset: Asset) -> str:
    header = f"**{asset.id}** ({asset.asset_type}, page {asset.page})"
    if asset.caption:
        header += f" — {asset.caption}"

    if asset.asset_type == "figure":
        body = f"![{asset.id}](/papers/{paper_id}/assets/{asset.filename})"
    elif asset.asset_type == "table":
        body = f"[Download table CSV](/papers/{paper_id}/assets/{asset.filename})"
    elif asset.asset_type == "pseudocode":
        body = f"[Download pseudocode](/papers/{paper_id}/assets/{asset.filename})"
    else:
        body = f"[{asset.filename}](/papers/{paper_id}/assets/{asset.filename})"
    return f"{header}\n\n{body}"
