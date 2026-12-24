# File: micro_map/micro_map.py
#
# Purpose: backend of the Micro Map page. MicroDatabase keeps floor plans (SVG per entity), the plan library, the
# colour rules of each object and the navigation context, in JSON files (no SQL database). microMapView is the
# Prewikka view: it serves the page (listing) and the routes used by htdocs/js/micro_map.js to read and write
# plans, presets, alerts and context. The template is templates/micro_map.mak.
#
# Comments in this file: "conf:" marks a value that is changed only in the code.
#
# Functions and routes, grouped by area (inside a group, in the order of the file):
#
#   --- JSON storage ---
#   MicroDatabase._get_storage_path                                       - Creates /tmp/prewikka_micro_map if missing and returns the path of floor_plans.json inside it.
#   MicroDatabase._load_storage                                           - Reads floor_plans.json and returns {assets, library}; falls back to empty lists on missing file, bad JSON or wrong types.
#   MicroDatabase._save_storage                                           - Writes the data to a temp file in the storage dir and atomically replaces floor_plans.json.
#   MicroDatabase.reset_all_floor_plans                                   - Overwrites the storage with empty assets and library, erasing every plan.
#
#   --- Floor plans per asset ---
#   MicroDatabase.insert_floor_plan_into_db                               - Creates or updates an SVG (and optional object_rules) under an asset, creating the asset if needed; returns {result, asset_ref, svg_name}.
#   MicroDatabase.get_floor_plan_from_db                                  - Returns {asset_ref, svg_name, svg_content, object_rules} for one asset/SVG pair, or None if missing.
#   MicroDatabase.get_plans_list                                          - Returns the list of SVG names saved for one asset (empty list if none).
#   MicroDatabase.get_plans_list_bulk                                     - Returns a dict asset_ref -> list of SVG names for many assets in a single storage read.
#   MicroDatabase.save_object_rules                                       - Stores the rules list for one SVG object id of an asset's plan; returns status success or no_match.
#   MicroDatabase.delete_floor_plan_from_db                               - Removes one SVG from an asset, dropping the asset when it has no SVG left; returns success or no_match.
#   MicroDatabase.add_floor_plan_to_assets_without_plans                  - Gives the SVG to each listed asset that has no plan yet, skipping those that have one; returns applied/skipped lists.
#   microMapView.add_floor_plan                                           - Route POST /micro_map/add_micro_floor_plan: saves an SVG with optional object_rules JSON for an asset; returns {result, asset_ref, svg_name}.
#   microMapView.load_floor_plan                                          - Route POST /micro_map/load_micro_floor_plan: returns the stored plan (svg_content, object_rules) or null.
#   microMapView.get_plans_list                                           - Route POST /micro_map/get_micro_plans_list: returns the JSON list of SVG names of one asset.
#   microMapView.get_plans_list_bulk                                      - Route POST /micro_map/get_micro_plans_list_bulk: takes asset_refs (body or param) and returns a dict asset_ref -> SVG names.
#   microMapView.save_micro_object_rules                                  - Route POST /micro_map/save_micro_object_rules: saves colour rules for one SVG object; returns success or no_match.
#   microMapView.delete_floor_plan                                        - Route POST /micro_map/delete_micro_floor_plan: deletes one SVG of an asset; returns success or no_match.
#
#   --- Plan library ---
#   MicroDatabase._clean_library_name                                     - Trims the SVG name and raises a user error if it is empty.
#   MicroDatabase.get_library_plans                                       - Returns the names of all plans in the library (plans not tied to an entity).
#   MicroDatabase.add_plan_to_library                                     - Adds an SVG to the library after checking it contains '<svg'; returns exists unless replace is set.
#   MicroDatabase.delete_plan_from_library                                - Removes a plan from the library by name; returns success or no_match.
#   MicroDatabase.associate_library_plan                                  - Copies a library plan to an asset (creating it if needed); replace resets that copy's object_rules.
#   microMapView.list_floor_plan_library                                  - Route GET/POST /micro_map/list_floor_plan_library: returns the JSON list of library plan names.
#   microMapView.add_floor_plan_to_library                                - Route POST /micro_map/add_floor_plan_to_library: adds an uploaded SVG to the library; returns success or exists.
#   microMapView.add_floor_plan_preset_to_library                         - Route POST /micro_map/add_floor_plan_preset_to_library: copies a preset SVG into the library; returns success or exists.
#   microMapView.delete_floor_plan_from_library                           - Route POST /micro_map/delete_floor_plan_from_library: deletes a library plan; returns success or no_match.
#   microMapView.associate_floor_plan                                     - Route POST /micro_map/associate_floor_plan: copies a library plan to an asset; returns success, exists or no_match.
#
#   --- Presets ---
#   microMapView._get_presets_dir                                         - Returns the package directory htdocs/samples/presets.
#   microMapView._sanitize_preset_filename                                - Validates a preset filename: non-empty, no path components, must end in .svg; returns it or raises a user error.
#   microMapView._load_floor_plan_preset_content                          - Reads a preset SVG from the presets directory (utf-8-sig) or raises 'Preset file not found'.
#   microMapView._format_preset_display_name                              - Turns a preset filename into a title-case label, stripping .drawio.svg/.svg and underscores; defaults to 'Sample'.
#   microMapView.list_floor_plan_presets                                  - Route GET /micro_map/list_floor_plan_presets: returns {status, presets:[{filename, display_name}]} of the preset SVGs.
#   microMapView.apply_floor_plan_preset_to_missing                       - Route POST /micro_map/apply_floor_plan_preset_to_missing: applies a preset to listed assets without plans; returns applied/skipped summary.
#
#   --- Navigation context ---
#   microMapView._get_navigation_context_path                             - Creates /tmp/prewikka_plugin_navigation if missing and returns the path of context.json.
#   microMapView._get_current_user_id                                     - Returns the current request user's id as string, or 'anonymous'.
#   microMapView._load_navigation_context                                 - Reads the navigation context file, returning {by_user: {}} on missing file or invalid content.
#   microMapView._save_navigation_context                                 - Writes the navigation context dict to context.json (non-atomic).
#   microMapView._pop_navigation_context_for_current_user                 - Removes and returns the current user's pending context (has_reference, asset_ref, ref_type, source, svg_name).
#   microMapView.get_navigation_context                                   - Route GET/POST /micro_map/get_micro_navigation_context: returns and consumes the user's pending navigation context as JSON.
#
#   --- Alerts query ---
#   microMapView.get_alerts_bulk_for_asset                                - Route POST /micro_map/get_micro_alerts_bulk_for_asset: queries IDMEFv2 alerts of an asset in a date range; returns {status, data, alerts_count, queried_fields}.
#   microMapView.get_alerts_bulk_for_asset._to_text                       - Local helper: converts a value (first element if list) to a trimmed string.
#   microMapView.get_alerts_bulk_for_asset._get                           - Local helper: returns row[index] or None if the row is too short.
#   microMapView.get_alerts_bulk_for_asset._normalize_dataprovider_value  - Local helper: recursively cleans dataprovider values, dropping None-like items and parsing stringified lists/dicts.
#
#   --- Routes and misc ---
#   microMapView.__init__                                                 - Initialises the view and creates the MicroDatabase helper.
#   microMapView.listing                                                  - Route GET/POST /micro_map (permission IDMEF_VIEW, menu Alerts > Micro Map): renders micro_map.mak as the main page.
#   microMapView.reset_micro_state                                        - Route POST /micro_map/reset_micro_state: wipes all stored plans and library; returns {status: success}.
#   microMapView._is_true                                                 - Static helper: True if the value is '1', 'true' or 'yes' (case-insensitive).
#   microMapView.get_time                                                 - Route GET /micro_map/get_micro_time: returns {start_date, end_date} of the Prewikka menu time range.
#   microMapView.navigate_to_macro_map                                    - Route POST /micro_map/navigate_to_macro_map: returns a redirect response to /macro_map.
#   microMapView.navigate_to_table_by_target_ip                           - Route POST /micro_map/navigate_to_table_by_target_ip: redirects to the IDMEFv2 alert listing filtered by target.ip, else no_match.
#   microMapView.download_svg_guide                                       - Route POST /micro_map/download_svg_guide: returns the draw.io SVG guide .md as {status, filename, content_type, data_base64}.


import pkg_resources
import os
import json
import tempfile
import ast
import base64

from prewikka import database, template, view, error, mainmenu, response
from prewikka.dataprovider import Criterion

class MicroDatabase(database.DatabaseHelper):
    def _get_storage_path(self):
        # conf: storage directory /tmp/prewikka_micro_map (world-writable, lost on reboot)
        storage_dir = "/tmp/prewikka_micro_map"
        if not os.path.exists(storage_dir):
            os.makedirs(storage_dir)
        # conf: storage file name floor_plans.json
        return os.path.join(storage_dir, "floor_plans.json")

    def _load_storage(self):
        storage_path = self._get_storage_path()

        if not os.path.isfile(storage_path):
            return {"assets": [], "library": []}

        try:
            with open(storage_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            return {"assets": [], "library": []}

        if not isinstance(data, dict):
            return {"assets": [], "library": []}

        assets = data.get("assets", [])
        if not isinstance(assets, list):
            return {"assets": [], "library": []}

        # Floor plans uploaded without an entity; a file saved before the library existed has none.
        library = data.get("library", [])
        if not isinstance(library, list):
            library = []

        return {"assets": assets, "library": library}

    def _save_storage(self, data):
        storage_path = self._get_storage_path()
        storage_dir = os.path.dirname(storage_path)

        fd, tmp_path = tempfile.mkstemp(prefix="floor_plans_", suffix=".tmp", dir=storage_dir)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as tmp_file:
                json.dump(data, tmp_file, ensure_ascii=False)
            os.replace(tmp_path, storage_path)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    # conf: default ref_type 'entity_name' for new assets
    def insert_floor_plan_into_db(self, asset_ref, svg_name, svg_content, ref_type="entity_name", object_rules=None):
        asset_ref = "" if asset_ref is None else str(asset_ref).strip()
        svg_name = "" if svg_name is None else str(svg_name).strip()
        ref_type = "entity_name" if ref_type is None else str(ref_type).strip()
        object_rules = object_rules if isinstance(object_rules, dict) else None

        if not asset_ref:
            raise error.PrewikkaUserError(_("Operation refused"), message=_("Missing asset_ref"))

        if not svg_name:
            raise error.PrewikkaUserError(_("Operation refused"), message=_("Missing svg_name"))

        if "<svg" not in str(svg_content or "").lower():
            raise error.PrewikkaUserError(_("Operation refused"), message=_("Invalid SVG content"))

        data = self._load_storage()
        assets = data["assets"]

        existing_asset = next((a for a in assets if a.get("asset_ref") == asset_ref), None)
        if not existing_asset:
            existing_asset = {
                "asset_ref": asset_ref,
                "ref_type": ref_type or "entity_name",
                "svg_items": []
            }
            assets.append(existing_asset)

        existing_asset["ref_type"] = ref_type or existing_asset.get("ref_type") or "entity_name"

        svg_items = existing_asset["svg_items"]
        existing_svg = next((item for item in svg_items if item.get("svg_name") == svg_name), None)
        if existing_svg:
            existing_svg["svg_content"] = svg_content
            if object_rules is not None:
                existing_svg["object_rules"] = object_rules
            elif not isinstance(existing_svg.get("object_rules"), dict):
                existing_svg["object_rules"] = {}
        else:
            svg_items.append({
                "svg_name": svg_name,
                "svg_content": svg_content,
                "object_rules": object_rules if object_rules is not None else {}
            })

        self._save_storage(data)

        return {"result": "SVG saved", "asset_ref": asset_ref, "svg_name": svg_name}

    def get_floor_plan_from_db(self, asset_ref, svg_name):
        asset_ref = "" if asset_ref is None else str(asset_ref).strip()
        svg_name = "" if svg_name is None else str(svg_name).strip()
        if not asset_ref or not svg_name:
            return None

        data = self._load_storage()
        assets = data["assets"]

        asset_entry = next((asset for asset in assets if asset.get("asset_ref") == asset_ref), None)
        if not asset_entry:
            return None

        svg_entry = next((item for item in asset_entry.get("svg_items", []) if item.get("svg_name") == svg_name), None)
        if not svg_entry:
            return None

        return {
            "asset_ref": asset_ref,
            "svg_name": svg_entry.get("svg_name"),
            "svg_content": svg_entry.get("svg_content"),
            "object_rules": svg_entry.get("object_rules") if isinstance(svg_entry.get("object_rules"), dict) else {}
        }

    def get_plans_list(self, asset_ref):
        asset_ref = "" if asset_ref is None else str(asset_ref).strip()
        if not asset_ref:
            return []

        data = self._load_storage()
        assets = data["assets"]

        asset_entry = next((asset for asset in assets if asset.get("asset_ref") == asset_ref), None)
        if not asset_entry:
            return []

        full_list = []
        for item in asset_entry.get("svg_items", []):
            if not isinstance(item, dict):
                continue
            name = item.get("svg_name")
            if isinstance(name, str) and name.strip():
                full_list.append(name)

        return full_list

    def get_plans_list_bulk(self, asset_refs):
        if not asset_refs:
            return {}
        data = self._load_storage()
        assets = data.get("assets", [])
        result = {}
        for asset_ref in asset_refs:
            asset_ref = str(asset_ref).strip()
            if not asset_ref:
                continue
            asset_entry = next((a for a in assets if a.get("asset_ref") == asset_ref), None)
            if not asset_entry:
                result[asset_ref] = []
                continue
            names = [
                item.get("svg_name") for item in asset_entry.get("svg_items", [])
                if isinstance(item, dict) and isinstance(item.get("svg_name"), str) and item.get("svg_name").strip()
            ]
            result[asset_ref] = names
        return result

    def save_object_rules(self, asset_ref, svg_name, object_id, rules):
        asset_ref = "" if asset_ref is None else str(asset_ref).strip()
        svg_name = "" if svg_name is None else str(svg_name).strip()
        object_id = "" if object_id is None else str(object_id).strip()

        if not asset_ref:
            raise error.PrewikkaUserError(_("Operation refused"), message=_("Missing asset_ref"))

        if not svg_name:
            raise error.PrewikkaUserError(_("Operation refused"), message=_("Missing svg_name"))

        if not object_id:
            raise error.PrewikkaUserError(_("Operation refused"), message=_("Missing object_id"))

        if not isinstance(rules, list):
            raise error.PrewikkaUserError(_("Operation refused"), message=_("Invalid rules payload"))

        data = self._load_storage()
        assets = data.get("assets", [])

        asset_entry = next((asset for asset in assets if asset.get("asset_ref") == asset_ref), None)
        if not asset_entry:
            return {"status": "no_match", "asset_ref": asset_ref, "svg_name": svg_name, "object_id": object_id}

        svg_entry = next((item for item in asset_entry.get("svg_items", []) if item.get("svg_name") == svg_name), None)
        if not svg_entry:
            return {"status": "no_match", "asset_ref": asset_ref, "svg_name": svg_name, "object_id": object_id}

        if not isinstance(svg_entry.get("object_rules"), dict):
            svg_entry["object_rules"] = {}

        svg_entry["object_rules"][object_id] = rules
        self._save_storage(data)

        return {"status": "success", "asset_ref": asset_ref, "svg_name": svg_name, "object_id": object_id}

    def delete_floor_plan_from_db(self, asset_ref, svg_name):
        asset_ref = "" if asset_ref is None else str(asset_ref).strip()
        svg_name = "" if svg_name is None else str(svg_name).strip()

        if not asset_ref:
            raise error.PrewikkaUserError(_("Operation refused"), message=_("Missing asset_ref"))

        if not svg_name:
            raise error.PrewikkaUserError(_("Operation refused"), message=_("Missing svg_name"))

        data = self._load_storage()
        assets = data.get("assets", [])

        asset_entry = next((asset for asset in assets if asset.get("asset_ref") == asset_ref), None)
        if not asset_entry:
            return {"status": "no_match", "asset_ref": asset_ref, "svg_name": svg_name}

        svg_items = asset_entry.get("svg_items", [])
        kept_items = [item for item in svg_items if str(item.get("svg_name") or "").strip() != svg_name]

        if len(kept_items) == len(svg_items):
            return {"status": "no_match", "asset_ref": asset_ref, "svg_name": svg_name}

        asset_entry["svg_items"] = kept_items

        if not kept_items:
            data["assets"] = [asset for asset in assets if asset is not asset_entry]

        self._save_storage(data)
        return {"status": "success", "asset_ref": asset_ref, "svg_name": svg_name}

    def reset_all_floor_plans(self):
        self._save_storage({"assets": [], "library": []})
        return {"status": "success"}

    def _clean_library_name(self, svg_name):
        svg_name = "" if svg_name is None else str(svg_name).strip()
        if not svg_name:
            raise error.PrewikkaUserError(_("Operation refused"), message=_("Missing svg_name"))
        return svg_name

    def get_library_plans(self):
        library = self._load_storage()["library"]
        return [
            item["svg_name"] for item in library
            if isinstance(item, dict) and isinstance(item.get("svg_name"), str) and item["svg_name"].strip()
        ]

    def add_plan_to_library(self, svg_name, svg_content, replace=False):
        svg_name = self._clean_library_name(svg_name)
        svg_content = "" if svg_content is None else str(svg_content)
        if "<svg" not in svg_content.lower():
            raise error.PrewikkaUserError(_("Operation refused"), message=_("The file is not an SVG"))

        data = self._load_storage()
        library = data["library"]
        existing = next((item for item in library if isinstance(item, dict) and item.get("svg_name") == svg_name), None)

        if existing and not replace:
            return {"status": "exists", "svg_name": svg_name}

        if existing:
            existing["svg_content"] = svg_content
        else:
            library.append({"svg_name": svg_name, "svg_content": svg_content})

        self._save_storage(data)
        return {"status": "success", "svg_name": svg_name, "replaced": bool(existing)}

    def delete_plan_from_library(self, svg_name):
        svg_name = self._clean_library_name(svg_name)

        data = self._load_storage()
        library = data["library"]
        kept_items = [item for item in library if not (isinstance(item, dict) and item.get("svg_name") == svg_name)]

        if len(kept_items) == len(library):
            return {"status": "no_match", "svg_name": svg_name}

        data["library"] = kept_items
        self._save_storage(data)
        return {"status": "success", "svg_name": svg_name}

    def associate_library_plan(self, asset_ref, svg_name, replace=False):
        asset_ref = "" if asset_ref is None else str(asset_ref).strip()
        svg_name = self._clean_library_name(svg_name)

        if not asset_ref:
            raise error.PrewikkaUserError(_("Operation refused"), message=_("Missing asset_ref"))

        data = self._load_storage()
        library_item = next(
            (item for item in data["library"] if isinstance(item, dict) and item.get("svg_name") == svg_name), None
        )
        if not library_item:
            return {"status": "no_match", "asset_ref": asset_ref, "svg_name": svg_name}

        assets = data["assets"]
        asset_entry = next((asset for asset in assets if asset.get("asset_ref") == asset_ref), None)
        if not asset_entry:
            asset_entry = {"asset_ref": asset_ref, "ref_type": "entity_name", "svg_items": []}
            assets.append(asset_entry)

        svg_items = asset_entry.setdefault("svg_items", [])
        existing_svg = next((item for item in svg_items if item.get("svg_name") == svg_name), None)

        if existing_svg and not replace:
            return {"status": "exists", "asset_ref": asset_ref, "svg_name": svg_name}

        # The entity gets its own copy: replacing a plan also drops its colour rules (start again from the library).
        if existing_svg:
            existing_svg["svg_content"] = library_item.get("svg_content")
            existing_svg["object_rules"] = {}
        else:
            svg_items.append({
                "svg_name": svg_name,
                "svg_content": library_item.get("svg_content"),
                "object_rules": {}
            })

        self._save_storage(data)
        return {"status": "success", "asset_ref": asset_ref, "svg_name": svg_name, "replaced": bool(existing_svg)}

    def add_floor_plan_to_assets_without_plans(self, asset_refs, svg_name, svg_content, ref_type="entity_name"):
        svg_name = "" if svg_name is None else str(svg_name).strip()
        ref_type = "entity_name" if ref_type is None else str(ref_type).strip()

        if not svg_name:
            raise error.PrewikkaUserError(_("Operation refused"), message=_("Missing svg_name"))

        normalized_refs = []
        for raw_ref in (asset_refs or []):
            asset_ref = "" if raw_ref is None else str(raw_ref).strip()
            if asset_ref:
                normalized_refs.append(asset_ref)

        deduplicated_refs = list(dict.fromkeys(normalized_refs))
        if not deduplicated_refs:
            return {
                "status": "success",
                "svg_name": svg_name,
                "requested": 0,
                "applied": 0,
                "applied_asset_refs": [],
                "skipped_asset_refs": []
            }

        data = self._load_storage()
        assets = data.get("assets", [])
        asset_map = {}
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            key = str(asset.get("asset_ref") or "").strip()
            if key:
                asset_map[key] = asset

        changed = False
        applied_asset_refs = []
        skipped_asset_refs = []

        for asset_ref in deduplicated_refs:
            existing_asset = asset_map.get(asset_ref)
            if not existing_asset:
                existing_asset = {
                    "asset_ref": asset_ref,
                    "ref_type": ref_type or "entity_name",
                    "svg_items": []
                }
                assets.append(existing_asset)
                asset_map[asset_ref] = existing_asset
                changed = True
            else:
                existing_asset["ref_type"] = ref_type or existing_asset.get("ref_type") or "entity_name"

            svg_items = existing_asset.get("svg_items")
            if not isinstance(svg_items, list):
                svg_items = []
                existing_asset["svg_items"] = svg_items
                changed = True

            has_existing_plan = any(
                isinstance(item, dict) and str(item.get("svg_name") or "").strip()
                for item in svg_items
            )
            if has_existing_plan:
                skipped_asset_refs.append(asset_ref)
                continue

            svg_items.append({
                "svg_name": svg_name,
                "svg_content": svg_content,
                "object_rules": {}
            })
            applied_asset_refs.append(asset_ref)
            changed = True

        if changed:
            self._save_storage(data)

        return {
            "status": "success",
            "svg_name": svg_name,
            "requested": len(deduplicated_refs),
            "applied": len(applied_asset_refs),
            "applied_asset_refs": applied_asset_refs,
            "skipped_asset_refs": skipped_asset_refs
        }

class microMapView(view.View):
    # conf: plugin static files folder 'htdocs' published as 'micro_map'
    plugin_htdocs = (("micro_map", pkg_resources.resource_filename(__name__, 'htdocs')),)

    def __init__(self):
        view.View.__init__(self)
        self._db = MicroDatabase()

    # conf: main route /micro_map, permission IDMEF_VIEW, menu Alerts > Micro Map
    @view.route("/micro_map", methods=["GET", "POST"], permissions=[N_("IDMEF_VIEW")], menu=(N_("Alerts"), N_("Micro Map")))
    def listing(self):
        return view.ViewResponse(template.PrewikkaTemplate(__name__, "templates/micro_map.mak").render(), menu=mainmenu.HTMLMainMenu())

    def _get_presets_dir(self):
        # conf: presets folder htdocs/samples/presets
        return pkg_resources.resource_filename(__name__, "htdocs/samples/presets")

    def _sanitize_preset_filename(self, raw_filename):
        if raw_filename is None:
            raise error.PrewikkaUserError(_("Operation refused"), message=_("Missing preset filename"))

        filename = str(raw_filename).strip()
        if not filename:
            raise error.PrewikkaUserError(_("Operation refused"), message=_("Missing preset filename"))

        safe_name = os.path.basename(filename)
        if safe_name != filename:
            raise error.PrewikkaUserError(_("Operation refused"), message=_("Invalid preset filename"))

        if not safe_name.lower().endswith(".svg"):
            raise error.PrewikkaUserError(_("Operation refused"), message=_("Preset must be an SVG file"))

        return safe_name

    def _load_floor_plan_preset_content(self, safe_name):
        presets_dir = self._get_presets_dir()
        file_path = os.path.join(presets_dir, safe_name)

        if not os.path.isfile(file_path):
            raise error.PrewikkaUserError(_("Operation refused"), message=_("Preset file not found"))

        with open(file_path, "r", encoding="utf-8-sig") as f:
            return f.read()

    def _format_preset_display_name(self, filename):
        safe_name = os.path.basename(str(filename or "").strip())
        if not safe_name:
            # conf: default preset display name 'Sample'
            return "Sample"

        lower_name = safe_name.lower()
        if lower_name.endswith(".drawio.svg"):
            base_name = safe_name[:-len(".drawio.svg")]
        elif lower_name.endswith(".svg"):
            base_name = safe_name[:-len(".svg")]
        else:
            base_name = safe_name

        cleaned = " ".join(base_name.replace("_", " ").split())
        if not cleaned:
            return "Sample"

        return cleaned.title()

    def _get_navigation_context_path(self):
        # conf: navigation context directory /tmp/prewikka_plugin_navigation (shared with other plugins)
        storage_dir = "/tmp/prewikka_plugin_navigation"
        if not os.path.exists(storage_dir):
            os.makedirs(storage_dir)
        # conf: navigation context file name context.json
        return os.path.join(storage_dir, "context.json")

    def _get_current_user_id(self):
        user_obj = env.request.__dict__.get("user")
        if user_obj and getattr(user_obj, "id", None):
            return str(user_obj.id)
        # conf: fallback user id 'anonymous'
        return "anonymous"

    def _load_navigation_context(self):
        path = self._get_navigation_context_path()
        if not os.path.isfile(path):
            return {"by_user": {}}

        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict) and isinstance(data.get("by_user"), dict):
                    return data
        except Exception:
            pass

        return {"by_user": {}}

    def _save_navigation_context(self, data):
        path = self._get_navigation_context_path()
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)

    def _pop_navigation_context_for_current_user(self):
        data = self._load_navigation_context()
        by_user = data.get("by_user", {})
        user_id = self._get_current_user_id()

        context = by_user.pop(user_id, None)
        data["by_user"] = by_user
        self._save_navigation_context(data)

        if not isinstance(context, dict):
            return {
                "has_reference": False,
                "asset_ref": "",
                "ref_type": "",
                "source": "",
                "svg_name": ""
            }

        asset_ref = str(context.get("asset_ref") or "").strip()
        ref_type = str(context.get("ref_type") or "").strip()
        source = str(context.get("source") or "").strip()
        svg_name = str(context.get("svg_name") or "").strip()

        return {
            "has_reference": bool(asset_ref),
            "asset_ref": asset_ref,
            "ref_type": ref_type,
            "source": source,
            "svg_name": svg_name
        }

    @view.route("/micro_map/get_micro_navigation_context", methods=["GET", "POST"])
    def get_navigation_context(self):
        return self._pop_navigation_context_for_current_user()

    @view.route("/micro_map/list_floor_plan_presets", methods=["GET"])
    def list_floor_plan_presets(self):
        presets_dir = self._get_presets_dir()

        if not os.path.isdir(presets_dir):
            return {"status": "success", "presets": []}

        filenames = [
            name for name in os.listdir(presets_dir)
            if name.lower().endswith(".svg") and os.path.isfile(os.path.join(presets_dir, name))
        ]
        filenames.sort()

        presets = []
        seen_keys = set()
        for name in filenames:
            display_name = self._format_preset_display_name(name)
            unique_key = f"{display_name.lower()}::{name.lower()}"
            if unique_key in seen_keys:
                continue
            seen_keys.add(unique_key)
            presets.append({
                "filename": name,
                "display_name": display_name
            })

        return {"status": "success", "presets": presets}

    @view.route("/micro_map/reset_micro_state", methods=["POST"])
    def reset_micro_state(self):
        return self._db.reset_all_floor_plans()

    @view.route("/micro_map/apply_floor_plan_preset_to_missing", methods=["POST"])
    def apply_floor_plan_preset_to_missing(self):
        safe_name = self._sanitize_preset_filename(env.request.parameters.get("filename"))

        raw_asset_refs = env.request.parameters.get("asset_refs")
        asset_refs = []
        if raw_asset_refs:
            try:
                parsed = json.loads(raw_asset_refs)
                if isinstance(parsed, list):
                    asset_refs = parsed
            except Exception:
                asset_refs = []

        svg_content = self._load_floor_plan_preset_content(safe_name)

        return self._db.add_floor_plan_to_assets_without_plans(
            asset_refs=asset_refs,
            svg_name=safe_name,
            svg_content=svg_content,
            ref_type="entity_name"
        )

    @staticmethod
    def _is_true(value):
        # conf: accepted truthy strings for the replace flag: 1, true, yes
        return str(value or "").strip().lower() in ("1", "true", "yes")

    @view.route("/micro_map/list_floor_plan_library", methods=["GET", "POST"])
    def list_floor_plan_library(self):
        return self._db.get_library_plans()

    @view.route("/micro_map/add_floor_plan_to_library", methods=["POST"])
    def add_floor_plan_to_library(self):
        params = env.request.parameters
        return self._db.add_plan_to_library(
            params.get("svg_name"), params.get("svg_content"), replace=self._is_true(params.get("replace"))
        )

    @view.route("/micro_map/add_floor_plan_preset_to_library", methods=["POST"])
    def add_floor_plan_preset_to_library(self):
        params = env.request.parameters
        safe_name = self._sanitize_preset_filename(params.get("filename"))
        return self._db.add_plan_to_library(
            safe_name, self._load_floor_plan_preset_content(safe_name), replace=self._is_true(params.get("replace"))
        )

    @view.route("/micro_map/delete_floor_plan_from_library", methods=["POST"])
    def delete_floor_plan_from_library(self):
        return self._db.delete_plan_from_library(env.request.parameters.get("svg_name"))

    @view.route("/micro_map/associate_floor_plan", methods=["POST"])
    def associate_floor_plan(self):
        params = env.request.parameters
        return self._db.associate_library_plan(
            params.get("asset_ref"), params.get("svg_name"), replace=self._is_true(params.get("replace"))
        )

    @view.route("/micro_map/get_micro_alerts_bulk_for_asset", methods=["POST"])
    def get_alerts_bulk_for_asset(self):
        def _to_text(v):
            if v is None:
                return ""
            if isinstance(v, (list, tuple)):
                if not v:
                    return ""
                return _to_text(v[0])
            return str(v).strip()

        def _get(row, index):
            return row[index] if len(row) > index else None

        def _normalize_dataprovider_value(value):
            if value is None:
                return None

            if isinstance(value, dict):
                return value

            if isinstance(value, (list, tuple)):
                normalized = [_normalize_dataprovider_value(item) for item in value]
                normalized = [item for item in normalized if item is not None]

                if len(normalized) == 0:
                    return None
                if len(normalized) == 1:
                    return normalized[0]
                return normalized

            text = str(value).strip()

            if text in ["", "None", "[None]"]:
                return None

            if (text.startswith("[") and text.endswith("]")) or (text.startswith("{") and text.endswith("}")):
                try:
                    parsed = ast.literal_eval(text)
                    return _normalize_dataprovider_value(parsed)
                except Exception:
                    pass

            return text

        payload = {}
        
        raw_body = getattr(env.request, "body", None)

        if raw_body:
            try:
                if isinstance(raw_body, bytes):
                    raw_body = raw_body.decode("utf-8", errors="ignore")
                parsed = json.loads(raw_body)
                if isinstance(parsed, dict):
                    payload = parsed
            except Exception:
                payload = {}

        params = env.request.parameters or {}

        asset_ref = _to_text(payload.get("asset_ref") or params.get("asset_ref"))
        # conf: default alert query ref_type 'entity_name'
        ref_type = _to_text(payload.get("ref_type") or params.get("ref_type") or "entity_name")
        start_date = _to_text(payload.get("start_date") or params.get("start_date"))
        end_date = _to_text(payload.get("end_date") or params.get("end_date"))

        if not asset_ref:
            return {"status": "no_match", "data": [], "alerts_count": 0}

        # conf: mapping of 41 output names to idmefv2 fields queried per alert (entity, target, analyzer, sensor, source)
        query_field_specs = [
            ("entity_name", "idmefv2.entityname"),
            ("priority", "idmefv2.priority"),
            ("type", "idmefv2.type"),
            ("category", "idmefv2.category"),
            ("description", "idmefv2.description"),
            ("create_time", "idmefv2.create_time"),
            ("start_time", "idmefv2.start_time"),

            ("target_id", "idmefv2.target.id"),
            ("target_ip", "idmefv2.target.ip"),
            ("target_hostname", "idmefv2.target.hostname"),
            ("target_category", "idmefv2.target.category"),
            ("target_location", "idmefv2.target.location"),
            ("target_geolocation", "idmefv2.target.geolocation"),

            ("analyzer_id", "idmefv2.analyzer.id"),
            ("analyzer_ip", "idmefv2.analyzer.ip"),
            ("analyzer_name", "idmefv2.analyzer.name"),
            ("analyzer_hostname", "idmefv2.analyzer.hostname"),
            ("analyzer_model", "idmefv2.analyzer.model"),
            ("analyzer_category", "idmefv2.analyzer.category"),
            ("analyzer_data", "idmefv2.analyzer.data"),
            ("analyzer_method", "idmefv2.analyzer.method"),
            ("analyzer_location", "idmefv2.analyzer.location"),
            ("analyzer_geolocation", "idmefv2.analyzer.geolocation"),

            ("sensor_id", "idmefv2.sensor.id"),
            ("sensor_ip", "idmefv2.sensor.ip"),
            ("sensor_name", "idmefv2.sensor.name"),
            ("sensor_hostname", "idmefv2.sensor.hostname"),
            ("sensor_model", "idmefv2.sensor.model"),
            ("sensor_location", "idmefv2.sensor.location"),
            ("sensor_geolocation", "idmefv2.sensor.geolocation"),
            ("sensor_capturezone", "idmefv2.sensor.capture_zone"),

            ("source_id", "idmefv2.source.id"),
            ("source_ip", "idmefv2.source.ip"),
            ("source_hostname", "idmefv2.source.hostname"),
            ("source_category", "idmefv2.source.category"),
            ("source_location", "idmefv2.source.location"),
            ("source_geolocation", "idmefv2.source.geolocation"),
            ("source_note", "idmefv2.source.note"),
        ]

        query_fields = [field_path for _, field_path in query_field_specs]

        criteria = Criterion()
        if start_date:
            criteria += Criterion('idmefv2.create_time', '>=', start_date)
        if end_date:
            criteria += Criterion('idmefv2.create_time', '<=', end_date)

        # conf: ref_type values that switch the alert filter to target.ip: ip, target_ip, idmefv2.target.ip
        if ref_type in ["ip", "target_ip", "idmefv2.target.ip"]:
            criteria += Criterion('idmefv2.target.ip', '=', asset_ref)
        else:
            criteria += Criterion('idmefv2.entityname', '=', asset_ref)

        ret = env.dataprovider.query(query_fields, criteria)

        data = []
        for row in ret:
            item = {}
            for index, (output_name, _field_path) in enumerate(query_field_specs):
                item[output_name] = _normalize_dataprovider_value(_get(row, index))

            if not item.get("analyzer"):
                item["analyzer"] = item.get("analyzer_hostname") or item.get("analyzer_name") or item.get("analyzer_ip")

            data.append(item)

        return {
            "status": "success",
            "data": data,
            "alerts_count": len(data),
            "queried_fields": query_fields
        }

    @view.route("/micro_map/get_micro_time", methods=["GET"])
    def get_time(self):
        return {
            "start_date": env.request.menu.start, 
            "end_date": env.request.menu.end
        }

    @view.route("/micro_map/add_micro_floor_plan", methods=["POST"])
    def add_floor_plan(self):
        asset_ref = env.request.parameters.get("asset_ref")
        ref_type = env.request.parameters.get("ref_type")
        svg_name = env.request.parameters.get("svg_name")
        svg_content = env.request.parameters.get("svg_content")
        object_rules_raw = env.request.parameters.get("object_rules")
        object_rules = None

        if object_rules_raw:
            try:
                parsed_rules = json.loads(object_rules_raw)
                if isinstance(parsed_rules, dict):
                    object_rules = parsed_rules
            except Exception:
                object_rules = None

        result = self._db.insert_floor_plan_into_db(asset_ref, svg_name, svg_content, ref_type, object_rules=object_rules)
        return result

    @view.route("/micro_map/load_micro_floor_plan", methods=["POST"])
    def load_floor_plan(self):
        asset_ref = env.request.parameters.get("asset_ref")
        svg_name = env.request.parameters.get("svg_name")

        return self._db.get_floor_plan_from_db(asset_ref, svg_name)
    
    @view.route("/micro_map/get_micro_plans_list", methods=["POST"])
    def get_plans_list(self):
        asset_ref = env.request.parameters.get("asset_ref")
        result = self._db.get_plans_list(asset_ref)

        return result

    @view.route("/micro_map/get_micro_plans_list_bulk", methods=["POST"])
    def get_plans_list_bulk(self):
        asset_refs = []
        raw_body = getattr(env.request, "body", None)
        if raw_body:
            try:
                if isinstance(raw_body, bytes):
                    raw_body = raw_body.decode("utf-8", errors="ignore")
                parsed = json.loads(raw_body)
                if isinstance(parsed, list):
                    asset_refs = parsed
                elif isinstance(parsed, dict):
                    asset_refs = parsed.get("asset_refs", [])
            except Exception:
                pass
        if not asset_refs:
            raw = (env.request.parameters or {}).get("asset_refs")
            if raw:
                try:
                    asset_refs = json.loads(raw)
                except Exception:
                    pass
        if not isinstance(asset_refs, list):
            asset_refs = []
        return self._db.get_plans_list_bulk(asset_refs)

    @view.route("/micro_map/save_micro_object_rules", methods=["POST"])
    def save_micro_object_rules(self):
        asset_ref = env.request.parameters.get("asset_ref")
        svg_name = env.request.parameters.get("svg_name")
        object_id = env.request.parameters.get("object_id")
        rules_raw = env.request.parameters.get("rules")

        try:
            rules = json.loads(rules_raw or "[]")
        except ValueError:
            raise error.PrewikkaUserError(_("Operation refused"), message=_("Invalid rules payload"))

        return self._db.save_object_rules(asset_ref, svg_name, object_id, rules)

    @view.route("/micro_map/delete_micro_floor_plan", methods=["POST"])
    def delete_floor_plan(self):
        asset_ref = env.request.parameters.get("asset_ref")
        svg_name = env.request.parameters.get("svg_name")
        return self._db.delete_floor_plan_from_db(asset_ref, svg_name)

    @view.route("/micro_map/navigate_to_macro_map", methods=["POST"])
    def navigate_to_macro_map(self):
        # conf: redirect target /macro_map
        return response.PrewikkaRedirectResponse("/macro_map")

    @view.route("/micro_map/navigate_to_table_by_target_ip", methods=["POST"])
    def navigate_to_table_by_target_ip(self):
        target_ip = (env.request.parameters.get("target_ip") or "").strip()
        if not target_ip:
            return {"status": "no_match", "data": []}

        criteria = Criterion()
        criteria += Criterion('idmefv2.target.ip', '=', target_ip)

        link = None
        linkview = env.viewmanager.get(datatype="idmefv2", keywords=["listing"])
        if linkview:
            link = linkview[-1].make_url(criteria=criteria, **env.request.menu.get_parameters())
            return response.PrewikkaRedirectResponse(link)

        return {"status": "no_match", "data": []}

    @view.route("/micro_map/download_svg_guide", methods=["POST"])
    def download_svg_guide(self):
        # conf: SVG guide file name drawio_svg_template_guide.md
        filename = "drawio_svg_template_guide.md"
        # conf: SVG guide folder htdocs/samples
        samples_dir = pkg_resources.resource_filename(__name__, "htdocs/samples")
        file_path = os.path.join(samples_dir, filename)

        if not os.path.isfile(file_path):
            raise error.PrewikkaUserError(_("Operation refused"), message=_("File not found"))

        with open(file_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("ascii")

        return {
            "status": "success",
            "filename": filename,
            # conf: download content type application/octet-stream
            "content_type": "application/octet-stream",
            "data_base64": b64
        }
