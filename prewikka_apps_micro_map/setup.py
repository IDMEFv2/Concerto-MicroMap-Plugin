# File: setup.py
#
# Purpose: packaging of the Micro Map plugin (prewikka-apps-micro_map). It declares the entry points for the
# Prewikka view (Micro_Map) and for the database update scripts (micro_map.sql), and the data files shipped
# with the package (templates, CSS, JS, sample SVG presets and the template guide).
# conf: the plugin version is set here (version=) and is shown in the page by templates/micro_map.mak.
#
# Functions: none (only the setup() call).

from setuptools import setup, find_packages

setup(name="prewikka-apps-micro_map",
      version="1.2.1",
      author="Marco Compagno",
      author_email="marco_compagno@elmisoftware.com",
      url="https://www.prelude-siem.org",
      packages=find_packages(),
      install_requires=["prewikka >= 5.0.0"],
      entry_points={
          "prewikka.views": [
              "Micro_Map = micro_map:Micro_Map",
          ],
          'prewikka.updatedb': [
            'micro_map = micro_map.sql'
        ]
      },
      package_data={
          "micro_map": [
              "templates/*.mak",
              "sql/*.py",
              "htdocs/css/*.css",
              "htdocs/js/*.js",
              "htdocs/samples/*.md",
              "htdocs/samples/presets/*.svg"
          ],
      },
      
)