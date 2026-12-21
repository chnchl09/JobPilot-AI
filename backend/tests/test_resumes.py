from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from pypdf import PdfWriter


def upload(
    client, headers, name="resume.txt", content=b"Python engineer\nFlask and SQL"
):
    return client.post(
        "/api/v1/resumes",
        data={"file": (BytesIO(content), name)},
        headers=headers,
        content_type="multipart/form-data",
    )


def test_resume_upload_extract_download_and_delete(client, app, auth_headers):
    created = upload(client, auth_headers, "../ada-resume.txt")
    resume = created.get_json()["resume"]

    assert created.status_code == 201
    assert resume["filename"] == "ada-resume.txt"
    assert resume["parse_status"] == "parsed"
    assert resume["file_size"] == len(b"Python engineer\nFlask and SQL")

    text = client.get(f"/api/v1/resumes/{resume['id']}/text", headers=auth_headers)
    downloaded = client.get(
        f"/api/v1/resumes/{resume['id']}/file", headers=auth_headers
    )
    listed = client.get("/api/v1/resumes", headers=auth_headers)
    path = Path(app.config["RESUME_STORAGE_DIR"]) / next(
        path.name for path in Path(app.config["RESUME_STORAGE_DIR"]).iterdir()
    )

    assert text.get_json() == {
        "text": "Python engineer\nFlask and SQL", "parse_status": "parsed"
    }
    assert downloaded.data == b"Python engineer\nFlask and SQL"
    assert downloaded.headers["Content-Disposition"].startswith("attachment;")
    assert listed.get_json()["items"][0]["id"] == resume["id"]
    assert path.is_file()
    downloaded.close()

    deleted = client.delete(f"/api/v1/resumes/{resume['id']}", headers=auth_headers)

    assert deleted.status_code == 204
    assert not path.exists()


def test_resume_upload_rejects_unsupported_or_invalid_files(client, auth_headers):
    unsupported = upload(client, auth_headers, "resume.exe", b"not a resume")
    invalid_pdf = upload(client, auth_headers, "resume.pdf", b"not a PDF")
    empty = upload(client, auth_headers, "empty.txt", b"")

    assert unsupported.status_code == 400
    assert invalid_pdf.status_code == 400
    assert empty.status_code == 400


def test_resume_upload_enforces_file_size(client, auth_headers):
    response = upload(client, auth_headers, content=b"a" * (5 * 1024 * 1024 + 1))

    assert response.status_code == 400
    assert "5 MiB" in response.get_json()["error"]["message"]


def test_resume_text_and_file_are_private_to_owner(client, auth_headers):
    resume = upload(client, auth_headers).get_json()["resume"]
    other = client.post(
        "/api/v1/auth/register",
        json={
            "email": "resume-other@example.com",
            "password": "another-secure-password",
        },
    ).get_json()
    headers = {"Authorization": f"Bearer {other['token']}"}

    listed = client.get("/api/v1/resumes", headers=headers)
    text = client.get(f"/api/v1/resumes/{resume['id']}/text", headers=headers)
    downloaded = client.get(f"/api/v1/resumes/{resume['id']}/file", headers=headers)

    assert listed.get_json()["items"] == []
    assert text.status_code == 404
    assert downloaded.status_code == 404


def test_docx_resume_text_is_extracted(client, auth_headers):
    document_xml = (
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/'
        b'2006/main">'
        b'<w:body><w:p><w:r><w:t>Teaching Computer Science</w:t></w:r></w:p>'
        b'</w:body></w:document>'
    )
    content = BytesIO()
    with ZipFile(content, "w", ZIP_DEFLATED) as document:
        document.writestr("word/document.xml", document_xml)

    response = upload(client, auth_headers, "teacher.docx", content.getvalue())
    resume = response.get_json()["resume"]
    text = client.get(f"/api/v1/resumes/{resume['id']}/text", headers=auth_headers)

    assert response.status_code == 201
    assert text.get_json()["text"] == "Teaching Computer Science"


def test_resume_api_requires_authentication(client):
    response = client.get("/api/v1/resumes")

    assert response.status_code == 401


def test_blank_pdf_is_kept_with_no_text_status(client, auth_headers):
    pdf = PdfWriter()
    pdf.add_blank_page(width=72, height=72)
    content = BytesIO()
    pdf.write(content)

    response = upload(client, auth_headers, "scanned-resume.pdf", content.getvalue())

    assert response.status_code == 201
    assert response.get_json()["resume"]["parse_status"] == "no_text"
