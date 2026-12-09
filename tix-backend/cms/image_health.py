"""Bounded image download and format verification for the sitemap audit."""
import io
import requests
from PIL import Image
from xml.etree import ElementTree as ET

def check_image(url):
 result={'url':url}
 for attempt in range(2):
  try:
   with requests.get(url,stream=True,timeout=(6,15)) as r:
    result.update(status=r.status_code,content_type=r.headers.get('Content-Type',''),final_url=r.url)
    r.raise_for_status();body=bytearray()
    for chunk in r.iter_content(65536):
     body.extend(chunk)
     if len(body)>20*1024*1024:raise ValueError('Image exceeds 20MB check limit')
    if not body:raise ValueError('Empty image')
    if 'svg' in result['content_type']:
     if b'<!DOCTYPE' in body or b'<!ENTITY' in body:raise ValueError('XML declaration not accepted')
     if ET.fromstring(body).tag.split('}')[-1]!='svg':raise ValueError('Not SVG')
    else:
     with Image.open(io.BytesIO(body)) as im:
      result['format']=im.format;result['dimensions']=im.size;im.verify()
    result.update(ok=True,bytes=len(body));return result
  except Exception as exc:result.update(ok=False,error=type(exc).__name__+': '+str(exc)[:180])
 return result
