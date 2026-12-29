# Copyright (c) 2022 IBM Corp. All rights reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""Create resolved catalog from profile."""

import logging
from typing import Dict, Iterator, List, Optional
from uuid import uuid4

import trestle.oscal.catalog as cat
import trestle.oscal.profile as prof
from trestle.common.err import TrestleError
from trestle.common.list_utils import as_list, none_if_empty
from trestle.common.model_utils import ModelUtils
from trestle.core.catalog.catalog_interface import CatalogInterface
from trestle.core.pipeline import Pipeline
from trestle.oscal import common

logger = logging.getLogger(__name__)


class Prune(Pipeline.Filter):
    """Prune the catalog based on the import include rule."""

    def __init__(self, import_: prof.Import, profile: prof.Profile) -> None:
        """
        Inject the import.

        This needs to be created prior to knowing the catalog.
        The profile itself is only needed for debug messages.
        The import is one possibly several imports in that profile.
        """
        self._import = import_
        self._profile = profile

    def _controls_selected(
        self, select_list: Optional[List[prof.SelectControl]], cat_interface: CatalogInterface
    ) -> List[str]:
        control_ids: List[str] = []
        if select_list is not None:
            for select_control in select_list:
                if select_control.matching is not None:
                    raise TrestleError('Profiles with SelectControl based on matching are not supported.')
                include_children = select_control.with_child_controls == 'yes'
                if select_control.with_ids:
                    # In OSCAL 1.2.0, with_ids is a list of strings directly
                    for id_ in select_control.with_ids:
                        control_ids.append(id_)
                        if include_children:
                            control_ids.extend(cat_interface.get_dependent_control_ids(id_))
        return control_ids

    def _find_needed_control_ids(self, cat_interface: CatalogInterface) -> List[str]:
        """Get list of control_ids needed by profile in source catalog order."""
        # Handle Union type: Import1 has include_all, Import2 has include_controls
        if hasattr(self._import, 'include_controls') and self._import.include_controls is not None:
            include_ids = self._controls_selected(self._import.include_controls, cat_interface)
        else:
            if not hasattr(self._import, 'include_all') or self._import.include_all is None:
                logger.warning('Profile does not specify include-controls, so including all.')
            include_ids = cat_interface.get_control_ids()

        exclude_ids = self._controls_selected(self._import.exclude_controls, cat_interface)

        if not set(include_ids).issuperset(set(exclude_ids)):
            logger.debug(f'include_ids is not a superset of exclude_ids in import {self._import.href}')
        exclude_set = set(exclude_ids)
        needed_set = {id_ for id_ in include_ids if id_ not in exclude_set}
        catalog_ids = cat_interface.get_control_ids()
        ordered_ids = [id_ for id_ in catalog_ids if id_ in needed_set]
        if len(ordered_ids) != len(needed_set):
            catalog_id_set = set(catalog_ids)
            ordered_ids.extend(sorted(id_ for id_ in needed_set if id_ not in catalog_id_set))
        return ordered_ids

    def _prune_control(self, needed_ids: List[str], control: cat.Control, exclude_ids: List[str]) -> cat.Control:
        """
        Prune the control based on the Import requirements.

        This is only called if the control is needed
        Some or all of its sub_controls may not be needed
        This always returns the original control, possibly with fewer subcontrols
        """
        if control.controls is None:
            return control
        controls = []
        for sub_control in control.controls:
            if sub_control.id in needed_ids and sub_control.id not in exclude_ids:
                controls.append(self._prune_control(needed_ids, sub_control, exclude_ids))
                exclude_ids.append(sub_control.id)
        control.controls = none_if_empty(controls)
        return control

    def _prune_controls(
        self, needed_ids: List[str], catalog: cat.Catalog, cat_interface: CatalogInterface
    ) -> List[cat.Control]:
        loaded_ids: List[str] = []
        final_controls: List[cat.Control] = []
        for control_id in needed_ids:
            if control_id not in loaded_ids:
                control = cat_interface.get_control(control_id)
                if control is None:
                    msg = (
                        f'Profile titled "{self._profile.metadata.title}" references control {control_id} '
                        f'but it is not in catalog titled "{catalog.metadata.title}"'
                    )
                    raise TrestleError(msg)
                control = self._prune_control(needed_ids, control, loaded_ids)
                cat_interface.replace_control(control)
                loaded_ids.append(control_id)
                final_controls.append(control)
        return final_controls

    def _re_insert_child_controls(self, control: cat.Control) -> cat.Control:
        """Re insert this control and its children recursively."""
        new_controls = []
        for sub_control in as_list(control.controls):
            new_control = self._re_insert_child_controls(sub_control)
            new_controls.append(new_control)
        control.controls = none_if_empty(new_controls)
        return control

    def _re_insert_children(self, cat_interface: CatalogInterface) -> None:
        """Go through all controls in control dict and load child controls from control dict."""
        for control in cat_interface.get_all_controls_from_dict():
            _ = self._re_insert_child_controls(control)

    def _prune_catalog(self, catalog: cat.Catalog) -> cat.Catalog:
        """Prune the controls in the current catalog."""
        cat_interface = CatalogInterface(catalog)
        needed_ids = self._find_needed_control_ids(cat_interface)

        # if a control includes controls - only include those that we know are needed
        final_controls = self._prune_controls(needed_ids, catalog, cat_interface)

        self._re_insert_children(cat_interface)

        cat_controls: List[cat.Control] = []

        # build the needed groups of controls
        group_dict: Dict[str, cat.Group2] = {}
        for control in final_controls:
            group_id, group_title, group_class = cat_interface.get_group_info_by_control(control.id)
            if not group_id:
                cat_controls.append(control)
                continue
            group = group_dict.get(group_id)
            if group is None:
                group = cat.Group2(id=group_id, title=group_title, class_=group_class, controls=[control])
                group_dict[group_id] = group
            else:
                group.controls = [*as_list(group.controls), control]

        new_cat = cat.Catalog(
            uuid=str(uuid4()),
            metadata=catalog.metadata,
            back_matter=common.BackMatter(),
            controls=none_if_empty(cat_controls),
            groups=none_if_empty([*group_dict.values()]),
            params=catalog.params,
        )

        # find all referenced uuids - they should be 1:1 with those in backmatter
        needed_uuid_refs = ModelUtils.find_uuid_refs(new_cat)

        # prune the list of resources to only those that are needed
        new_resources: List[common.Resource] = []
        if catalog.back_matter and catalog.back_matter.resources:
            new_resources = [res for res in catalog.back_matter.resources if res.uuid in needed_uuid_refs]
        new_cat.back_matter = common.BackMatter(resources=none_if_empty(new_resources))

        return new_cat

    def process(self, catalog_iter: Iterator[cat.Catalog]) -> Iterator[cat.Catalog]:
        """
        Prune the catalog based on the include rule in the import_.

        This only processes the one catalog yielded by the one import in this pipeline.
        It must yield in order to have the merge filter loop over available imported catalogs.
        """
        catalog = next(catalog_iter)
        logger.debug(f'prune yielding catalog {catalog.metadata.title} with import {self._import.href}')
        yield self._prune_catalog(catalog)
