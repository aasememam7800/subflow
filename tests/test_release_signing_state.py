# -*- coding: utf-8 -*-
"""التوقيع: الخطوة اللي بتتكلم عن Authenticode لازم تقول الحقيقة اللي هي عليها.

مفيش خطوة في الـworkflow بتستورد شهادة ولا بتشغّل signtool، فالملفات اللي
بتطلع منه مش موقّعة. الخطوة القديمة كانت إما فاضية (مفيش سر: "signature check
skipped" وأخضر) أو مستحيلة (السر موجود: بتدور على توقيع صالح على ملفات مش
موقّعة، فتفشل دايمًا)، وعمرها ما أثبتت حاجة. الاختبارات دي بتمسك الحالتين:
الخطوة ما تدّعيش فحص حصل، والادّعاء اللي بتقوله («التوقيع مش متعمل») يفضل
صحيح على الملف نفسه.
"""
import os
import re

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(HERE, ".github", "workflows", "build-windows.yml")


def _read():
    with open(WORKFLOW, "r", encoding="utf-8") as handle:
        return handle.read()


def _step():
    """جسم الخطوة اللي بتقرا SUBFLOW_SIGNING_PFX_BASE64، مهما كان اسمها.

    البحث بالسر مش بالاسم: الاختبار لازم يلقى الخطوة القديمة كمان (اللي
    اسمها كان "Verify the Authenticode signature") عشان يقيس كلامها، مش
    يفشل إن الاسم اتغير.
    """
    blocks = []
    current = []
    for line in _read().splitlines():
        if line.startswith("      - name:"):
            if current:
                blocks.append(current)
            current = [line]
        elif current:
            current.append(line)
    if current:
        blocks.append(current)
    for block in blocks:
        if any("SIGNING_PFX_BASE64" in line for line in block):
            return "\n".join(block)
    raise AssertionError("no step reads SUBFLOW_SIGNING_PFX_BASE64 in build-windows.yml")


def _credential_branch(step):
    """الفرع اللي بيشتغل لما السر موجود: من شرطه لحد القوس اللي بيقفله."""
    marker = "if ($env:SIGNING_PFX_BASE64)"
    if marker not in step:
        raise AssertionError(
            "the step has no branch for a present signing credential; it only "
            "checks that the credential is missing and skips")
    start = step.index(marker)
    lines = step[start:].splitlines()
    block = [lines[0]]
    for line in lines[1:]:
        if line.strip() == "}":
            block.append(line)
            break
        block.append(line)
    return "\n".join(block)


def test_the_signature_step_does_not_call_itself_a_verification():
    """الاسم والكلام ما يقولوش إن فحص توقيع حصل، لأن مفيش توقيع يتفحص."""
    step = _step()
    first = step.splitlines()[0]
    assert "Verify" not in first, "the step still calls itself a verification: %s" % first
    assert "signature check skipped" not in step, (
        "the step still reports a skipped verification, which reads as if signing "
        "were handled")
    assert "not a verification" in step, (
        "the step does not say that what it prints is not a verification")
    assert "Report the signing status" in first, (
        "the step name does not say it reports a status: %s" % first)
    assert "signer" in step, "the step does not say anything about a signer"
    assert "if ($sig.Status -eq 'NotSigned') { $note = " in step, (
        "the signer note is not conditional on the status it describes")
    assert "applies no signature" in step, (
        "the step does not say that this workflow applies no signature")


def test_the_step_does_not_let_absence_of_a_signature_read_as_good():
    """غياب التوقيع مش حالة سليمة متحققة، والخطوة لازم تقول كده.

    الخطوة بتقرا حالة المنصة (NotSigned) وبتطبعها. من غير السطر ده، اللي
    بيقرا التقرير ممكن يقرا «NotSigned» كأنه نتيجة فحص عدّت، أو يحسب إن
    الخطوة أثبتت إن الملف مش موقّع بأي شكل. الاتنين مش اللي اتقاس.
    """
    step = _step()
    assert "not a verified good state" in step, (
        "the step does not say that the absence of a signature is not a verified "
        "good state")
    assert "It is not Valid" in step, "the step does not separate NotSigned from Valid"
    assert "does not prove that no signature exists in another form" in step, (
        "the step claims more than the status it read")
    assert "SmartScreen" in step, "the step does not say what the status means for a user"


def test_the_step_measures_the_status_instead_of_asserting_it():
    """«مش موقّع» خبر عن الملف، فبيتقاس: NotSigned، ومش أي حالة تانية."""
    step = _step()
    assert "Get-AuthenticodeSignature" in step, (
        "the step says the files are unsigned without reading their status")
    assert "'NotSigned'" in step, "the step does not require the NotSigned status"


def test_the_workflow_really_has_no_signing_step():
    """الادّعاء اللي الخطوة بتقوله لازم يفضل صح على الملف: مفيش توقيع هنا.

    لو حد ضاف توقيع بعدين، الاختبار ده بيفشل ويوريه إن رسالة الخطوة بقت
    قديمة - بدل ما الرسالة تفضل بتقول «التوقيع مش متعمل» والملفات موقّعة.
    """
    text = _read()
    assert not re.search(r"^\s*(&\s*)?signtool(\.exe)?\s", text, re.MULTILINE | re.IGNORECASE), (
        "the workflow runs signtool now, so the signature step's message is stale")
    assert "Import-PfxCertificate" not in text, (
        "the workflow imports a certificate now, so the signature step's message "
        "is stale")


def test_a_signing_credential_fails_instead_of_pretending():
    """سر موجود + مفيش توقيع = فشل بيقول إن التوقيع مش متعمل، مش فحص بيفشل."""
    step = _step()
    branch = _credential_branch(step)
    assert "Write-Error" in branch, "the credential branch does not fail"
    assert "signing is not implemented" in branch, (
        "the failure does not say why it cannot pass")
    assert re.search(r"^\s*exit 1\s*$", branch, re.MULTILINE), (
        "the credential branch does not exit non-zero")
    assert "Get-AuthenticodeSignature" not in branch, (
        "the credential branch verifies a signature that no step creates")
