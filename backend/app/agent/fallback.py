"""Rules-only reply writer: used when the model is unavailable (H11) or LLM_MODEL=fallback.
Builds a plain, safe reply from the evidence engine's facts, with sources for every statement."""
from __future__ import annotations

CAUSE_TEXT = {
    "DOC_MISMATCH": ("the bill of lading does not match the invoice / packing list, and a corrected B/L has been requested from the shipper",
                     "B/L tidak sepadan dengan invois / senarai pembungkusan, dan B/L yang dipinda telah diminta daripada pengirim"),
    "CUSTOMS_HS_QUERY": ("Customs has queried the tariff (HS) classification",
                         "Kastam telah membuat pertanyaan tentang klasifikasi tarif (kod HS)"),
    "CUSTOMS_VALUATION_QUERY": ("Customs is checking the declared value", "Kastam sedang menyemak nilai yang diisytiharkan"),
    "CUSTOMS_EXAM": ("Customs selected the container for physical examination", "Kastam memilih kontena untuk pemeriksaan fizikal"),
    "PERMIT_PENDING": ("the required permit / agency approval is still pending", "permit / kelulusan agensi yang diperlukan masih belum diluluskan"),
    "DUTY_UNPAID": ("import duty and tax are waiting for payment", "duti import dan cukai masih menunggu bayaran"),
    "DO_NOT_RELEASED": ("the shipping line has not released the delivery order", "syarikat perkapalan belum mengeluarkan delivery order"),
    "VESSEL_DELAY": ("the vessel arrived later than planned", "kapal tiba lewat daripada jadual"),
    "PORT_CONGESTION": ("the terminal reported yard congestion and gate-out delays", "terminal melaporkan kesesakan dan kelewatan gate-out"),
    "CONSIGNEE_NOT_READY": ("delivery was held at the consignee's request", "penghantaran ditangguhkan atas permintaan penerima"),
    "HAULIER_SHORTAGE": ("no trailer was available to collect the container", "tiada treler untuk mengambil kontena"),
    "MISSED_CUTOFF_DOCS": ("the shipping documents arrived after the vessel cut-off", "dokumen penghantaran diterima selepas cut-off kapal"),
    "VGM_MISSING": ("the verified gross mass (VGM) was not received before the cut-off", "VGM tidak diterima sebelum cut-off"),
    "K2_QUERY": ("Customs queried the export declaration (K2)", "Kastam membuat pertanyaan tentang deklarasi eksport (K2)"),
    "EXPORT_PERMIT_PENDING": ("the export licence / certificate was still pending", "lesen / sijil eksport masih belum diluluskan"),
    "ROLLED_BY_CARRIER": ("the carrier moved the booking to a later vessel", "syarikat perkapalan memindahkan tempahan ke kapal seterusnya"),
    "EMPTY_SHORTAGE": ("the depot had no empty container available", "depot tiada kontena kosong"),
}


def write(facts: dict, sources: dict, intents: list[str], lang: str) -> dict:
    ms = lang in ("ms", "mixed")
    i = 1 if ms else 0
    job, cause = facts["job_no"], facts["cause_code"]
    ev = [k for k in sources if k.startswith("E")][:2]
    stmts, parts = [], []
    parts.append("Terima kasih atas pertanyaan anda." if ms else "Thank you for your message.")
    if cause in CAUSE_TEXT:
        s = (f"Untuk {job}, kelewatan berlaku kerana {CAUSE_TEXT[cause][1]}." if ms
             else f"For {job}, the delay is because {CAUSE_TEXT[cause][0]}.")
        parts.append(s)
        stmts.append({"text": s, "sources": ev or ["D1"]})
    elif cause == "NO_ISSUE":
        s = (f"Kami tidak menemui sebarang isu untuk {job} setakat ini." if ms
             else f"We have not found any issue with {job} so far.")
        parts.append(s)
        stmts.append({"text": s, "sources": ["E1"] if "E1" in sources else ["D1"]})
    dd = facts.get("dd", {})
    if dd.get("total_myr", 0) > 0 and ("dd_charges" in intents or "why_held_or_delayed" in intents):
        if dd.get("running"):
            s = (f"Caj D&D sedang berjalan kerana kontena belum dipulangkan; jumlah akhir akan dimaklumkan." if ms
                 else "D&D is still running because the container has not been returned; we will confirm the final amount.")
        else:
            n = dd["chargeable_days"]
            s = (f"Caj D&D ialah RM{dd['total_myr']:,.2f} untuk {n} hari melebihi masa percuma." if ms
                 else f"The D&D charge is RM{dd['total_myr']:,.2f} for {n} day{'s' if n != 1 else ''} over the free time.")
        parts.append(s)
        stmts.append({"text": s, "sources": ["D1"]})
    docs = [k for k in sources if k.startswith("P") and "Documents required" in sources[k]["citation"]]
    if "what_to_do_documents" in intents and docs:
        items = "; ".join(sources[k]["text"].split(" ", 1)[1].rstrip(".") for k in docs[:3])
        s = f"Dokumen yang diperlukan: {items}." if ms else f"Documents needed from you: {items}."
        parts.append(s)
        stmts.append({"text": s, "sources": docs[:3]})
    parts.append("Kami akan memaklumkan perkembangan seterusnya." if ms else "We will keep you updated.")
    return {"reply": " ".join(parts), "statements": stmts, "cause_code": cause}
