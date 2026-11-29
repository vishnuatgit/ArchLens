"""Build hook: keep web-only modules out of the wheel.

setuptools cannot exclude single modules from a package, and `app/` mixes what the command line
needs with what only the web app uses. Everything else is configured in pyproject.toml.
"""

from setuptools import setup
from setuptools.command.build_py import build_py

WEB_ONLY_MODULES = {
    ("app", "dependencies"),
    ("app", "templating"),
    ("app.services", "badge_service"),
    ("app.services", "charts"),
    ("app.services", "seed_service"),
}


class BuildPy(build_py):
    def find_package_modules(self, package, package_dir):
        return [
            module
            for module in super().find_package_modules(package, package_dir)
            if (module[0], module[1]) not in WEB_ONLY_MODULES
        ]


setup(cmdclass={"build_py": BuildPy})
