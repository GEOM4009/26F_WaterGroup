# Configuration file for the Sphinx documentation builder.
#
# For the full list of built-in configuration values, see the documentation:
# https://www.sphinx-doc.org/en/master/usage/configuration.html

# -- Path setup -------------------------------------------------------
# If extensions (or modules to document with autodoc) are in another di
# add these directories to sys.path here. If the directory is relative
# documentation root, use os.path.abspath to make it absolute, like sho
#
import os
import sys
sys.path.insert(0, os.path.abspath('..'))

# -- Project information -----------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#project-information

project = 'WheresMyWater'
copyright = '2026, Samuel Galazka, Stella McTaggart, Charles Pianosi, Malcolm Smith Robson'
author = 'Samuel Galazka, Stella McTaggart, Charles Pianosi, Malcolm Smith Robson'
release = 'v1.0'

# -- General configuration ---------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#general-configuration

extensions = [
'sphinx.ext.autodoc',
'sphinx.ext.todo',
'sphinx.ext.viewcode',
'numpydoc',
'myst_parser',
]
# both rst and md files can be used here...
source_suffix = ['.rst', '.md']

templates_path = ['_templates']
exclude_patterns = ['_build', 'Thumbs.db', '.DS_Store']



# -- Options for HTML output -------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#options-for-html-output

html_theme = 'alabaster'
html_static_path = ['_static']
