# SPDX-License-Identifier: Apache-2.0
"""The Business Model as a document, out and back in (0.42, docs/plans/bm-document.md).

- `build`: the document's content, one builder for every format (no model, no rows).
- `write`: the PDF, Markdown and Word writers (they add nothing).
- `read`: an uploaded document → one change list, by code first; `model_read` for the rest.
- `apply`: Apply as one Business Model version (with watches, answers, suggestions), Undo.

Not in `othor.ontology`: the reader uses the upload checks and the model gateway, which the
Ontology package never imports (the nightly run reads through it).
"""
