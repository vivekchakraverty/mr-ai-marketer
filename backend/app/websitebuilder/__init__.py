"""Website Builder: turn a design (HTML mockup, Claude Design export or share link, Figma
link) into clean, responsive website code.

  sources.py   read each kind of design into one DesignSource
  figma.py     the Figma REST API: frames, layout, text, colors, images
  render.py    headless Chromium: render a mockup, take its DOM and a screenshot
  generate.py  prompt a Hugging Face model and parse the files it returns
  package.py   write the site, zip it and build a self-contained preview
"""
