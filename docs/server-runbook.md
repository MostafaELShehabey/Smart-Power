# Server runbook

What a server needs outside the app, so the test site and the real one are set up the same way
(Eng. Mohamed: the test site is built as the real one, 20-12-2026).

## Uploads up to 100 MB (21-12-2026)

The Smart Power Database takes the company's videos and catalogues. A file up to 100 MB is taken;
a larger video is first made smaller (a lower quality), and one still over 100 MB is kept on
Google Drive with a link in the database.

Three limits must agree, or the smallest one refuses the file:

1. **Frappe** (`max_file_size` in the site's `site_config.json`): set by the app on install and on
   every migrate (`smart_power.sp_core.setup.install.ensure_upload_limit`, 100 MB). A larger
   limit the site already has stays. Nothing to do by hand.
2. **Nginx** (`client_max_body_size`): bench writes 50m. Set it to `100m` (with room for the form
   around the file, `105m`) in the site's server block, then `sudo nginx -t && sudo systemctl
   reload nginx`. `bench setup nginx` writes the file again: set it after that too, or pass the
   value in `common_site_config.json` as `"nginx_client_max_body_size": "105m"` if this bench
   version reads it.
3. **The proxy in front of the site** (Cloudflare or another): its upload limit must be at least
   100 MB. Cloudflare's Free and Pro plans take 100 MB a request, which is the limit's edge: if
   a 100 MB file is refused there, keep the limit there and lower the app's to 95 MB, or upload
   on the server's own address.

Check: upload a 90 MB file in the database's «استيراد فولدر من الجهاز»; it is uploaded, not
listed under «أكبر من المسموح على السيرفر».

Backups grow with the videos: give the backup disk room for them.

## The PDFs' first page (21-12-2026)

The database shows a PDF by its first page, drawn by `pypdfium2` (in `pyproject.toml`). After the
deploy, `bench setup requirements` (or `bench pip install pypdfium2`) installs it, then
`bench migrate` runs `smart_power.patches.library_thumbnails` for the files already there. Without
it, a PDF shows its red «PDF» badge and nothing fails.

## Word documents shown as a page (21-12-2026)

The database's viewer shows a `.docx` as a page made by `mammoth` (in `pyproject.toml`): `bench setup
requirements` (or `bench pip install mammoth`), then restart. Without it the viewer shows the
document's paragraphs only. An old `.doc` is not shown; it downloads as before.
