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
from typing import Iterator, List, Optional, Union

import trestle.oscal.catalog as cat
import trestle.oscal.profile as prof
from trestle.common.common_types import OBT
from trestle.common.const import RESOLUTION_SOURCE, TRESTLE_INHERITED_PROPS_TRACKER
from trestle.common.err import TrestleError, TrestleNotFoundError
from trestle.common.list_utils import as_list, get_item_from_list, none_if_empty
from trestle.core.catalog.catalog_interface import CatalogInterface
from trestle.core.control_interface import ParameterRep
from trestle.core.pipeline import Pipeline
from trestle.oscal import OSCAL_VERSION, common

logger = logging.getLogger(__name__)

ProfileSetParameter = Union[prof.SetParameters, prof.SetParameters1]


class Modify(Pipeline.Filter):
    """Modify the controls based on the profile."""

    def __init__(
        self,
        profile: prof.Profile,
        change_prose: bool = False,
        block_adds: bool = False,
        block_params: bool = False,
        params_format: Optional[str] = None,
        param_rep: ParameterRep = ParameterRep.LEAVE_MOUSTACHE,
        show_value_warnings: bool = False,
        value_assigned_prefix: Optional[str] = None,
        value_not_assigned_prefix: Optional[str] = None,
    ) -> None:
        """Initialize the filter."""
        self._profile = profile
        self._block_adds = block_adds
        self._block_params = block_params
        self._change_prose = change_prose
        self._params_format = params_format
        self._param_rep = param_rep
        self.show_value_warnings = show_value_warnings
        self._value_assigned_prefix = value_assigned_prefix
        self._value_not_assigned_prefix = value_not_assigned_prefix
        logger.debug(f'modify initialize filter with profile {profile.metadata.title}')

    @staticmethod
    def _add_adds_to_part(part: common.Part, add: prof.Add) -> None:
        for attr in ['params', 'props', 'parts', 'links']:
            add_list = getattr(add, attr, None)
            if add_list:
                Modify._add_attr_to_part(part, add_list[:], attr, add.position)

    @staticmethod
    def _add_adds_outside_part(parent: Union[cat.Control, common.Part], add: prof.Add) -> None:
        """Add the params, props and links of a before or after add to the parent of its target."""
        for attr in ['params', 'props', 'links']:
            add_list = getattr(add, attr, None)
            if add_list:
                if isinstance(parent, cat.Control):
                    Modify._add_attr_to_control(parent, add_list[:], attr, None)
                else:
                    Modify._add_attr_to_part(parent, add_list[:], attr, None)

    @staticmethod
    def _check_params_receiver(receiver: Union[cat.Control, common.Part], add: prof.Add) -> None:
        """Reject an add whose params would land on a part, before anything is changed.

        Only a control can hold params, so an add targeting a nested part cannot carry them.
        """
        if add.params and isinstance(receiver, common.Part):
            position = add.position.value if add.position else 'unset'
            raise TrestleError(
                f'The add with by-id {add.by_id} and position {position} has params, but they would go '
                f'on part {receiver.id} and a part cannot hold params. Put the params in a separate add with no '
                'by-id, and keep the parts, props and links in this one.'
            )

    @staticmethod
    def _add_to_list(parts_list: List[common.Part], add: prof.Add, parent: Union[cat.Control, common.Part]) -> bool:
        """Add the contents of the add according to its by_id and position.

        Return True on success or False if id needed and not found.

        This is only called when by_id is not None.
        The add will be inserted if the id is found, or return False if not.
        This allows a separate recursive routine to search sub-lists for the id.
        Position before/after will put the parts adjacent to the target in the same list as target,
        and the other contents in the parent that owns that list, since they are added outside the target
        Position starting/ending will put the item within the target itself
        """
        for index, target in enumerate(parts_list):
            # find the matching part
            if target.id == add.by_id:
                outside = add.position in [prof.PositionValidValues.before, prof.PositionValidValues.after]
                Modify._check_params_receiver(parent if outside else target, add)
                if outside:
                    insert_index = index if add.position == prof.PositionValidValues.before else index + 1
                    for offset, new_item in enumerate(as_list(add.parts)):
                        parts_list.insert(insert_index + offset, new_item)
                    Modify._add_adds_outside_part(parent, add)
                else:
                    # if starting or ending or None, the adds go directly into this part according to type
                    Modify._add_adds_to_part(target, add)
                return True
        return False

    @staticmethod
    def _add_to_parts(parts: List[common.Part], add: prof.Add, parent: Union[cat.Control, common.Part]) -> bool:
        """
        Add the add to the parts.

        This is only called if add.by_id is not None.
        """
        if Modify._add_to_list(parts, add, parent):
            return True
        return any(part.parts is not None and Modify._add_to_parts(part.parts, add, part) for part in parts)

    @staticmethod
    def _add_attr_to_part(
        part: common.Part, items: List[OBT], attr: str, position: Optional[prof.PositionValidValues]
    ) -> None:
        attr_list = as_list(getattr(part, attr, None))
        # position may be None and if so will go at end
        if position in [prof.PositionValidValues.starting, prof.PositionValidValues.before]:
            items.extend(attr_list)
            attr_list = items
        else:
            attr_list.extend(items)
        setattr(part, attr, none_if_empty(attr_list))

    @staticmethod
    def _add_attr_to_control(
        control: cat.Control, items: List[OBT], attr: str, position: Optional[prof.PositionValidValues]
    ) -> None:
        attr_list = as_list(getattr(control, attr, None))
        if position in [prof.PositionValidValues.starting, prof.PositionValidValues.before]:
            items.extend(attr_list)
            attr_list = items
        else:
            attr_list.extend(items)
        setattr(control, attr, none_if_empty(attr_list))

    @staticmethod
    def _get_or_create_trestle_part(control: cat.Control, add: prof.Add) -> common.Part:
        """Get or create the trestle inherited props tracker part."""
        trestle_part = get_item_from_list(control.parts, TRESTLE_INHERITED_PROPS_TRACKER, lambda p: p.name)
        if trestle_part is None:
            trestle_part = common.Part(
                id=TRESTLE_INHERITED_PROPS_TRACKER, name=TRESTLE_INHERITED_PROPS_TRACKER, props=add.props
            )
            existing_parts = as_list(control.parts)
            existing_parts.append(trestle_part)
            control.parts = existing_parts
            trestle_part = control.parts[-1]
        return trestle_part

    @staticmethod
    def _add_props_to_part(part: common.Part, props: List[common.Property]) -> None:
        """Add props to a part, ensuring props list exists."""
        if part.props is None:
            part.props = list(props)
        else:
            part.props.extend(props)

    @staticmethod
    def _create_by_id_part(trestle_part: common.Part, add: prof.Add, by_id: str) -> common.Part:
        """Create a new by_id part within the trestle part."""
        new_part = common.Part(name=TRESTLE_INHERITED_PROPS_TRACKER + '_' + by_id, title=by_id, props=add.props)
        if trestle_part.parts is None:
            trestle_part.parts = [new_part]
        else:
            trestle_part.parts.append(new_part)
        return trestle_part.parts[-1]

    @staticmethod
    def _add_to_trestle_props(control: cat.Control, add: prof.Add) -> None:
        """Add props to special trestle part that keeps track of inherited props."""
        if not add.props:
            return

        trestle_part = Modify._get_or_create_trestle_part(control, add)

        if add.by_id is None or add.by_id == control.id:
            Modify._add_props_to_part(trestle_part, add.props)
        else:
            by_id_part = get_item_from_list(trestle_part.parts, add.by_id, lambda p: p.title)
            if by_id_part is None:
                Modify._create_by_id_part(trestle_part, add, add.by_id)
            else:
                Modify._add_props_to_part(by_id_part, add.props)

    @staticmethod
    def _add_to_control(control: cat.Control, add: prof.Add) -> None:
        """First step in applying Add to control."""
        if add.by_id is None or add.by_id == control.id:
            # add contents will be added to the control directly and with no recursion
            for attr in ['params', 'props', 'parts', 'links']:
                add_list = getattr(add, attr, None)
                if add_list:
                    Modify._add_attr_to_control(control, add_list[:], attr, add.position)
        else:
            # this is only called if add.by_id is not None
            parts = as_list(control.parts)
            if not Modify._add_to_parts(parts, add, control):
                logger.warning(f'Could not find id for add in control {control.id}: {add.by_id}')
            control.parts = none_if_empty(parts)
        Modify._add_to_trestle_props(control, add)

    @staticmethod
    def _set_overwrite_items(param: common.Parameter, set_param: ProfileSetParameter) -> None:
        # these overwrite
        if set_param.class_:
            param.class_ = set_param.class_
        if set_param.depends_on:
            param.depends_on = set_param.depends_on
        if set_param.label:
            param.label = set_param.label
        if set_param.usage:
            param.usage = set_param.usage
        # Handle Union type: SetParameters has values, SetParameters1 has select
        # Also check destination param has the field before setting
        if hasattr(set_param, 'values') and set_param.values and hasattr(param, 'values'):
            param.values = set_param.values
        if hasattr(set_param, 'select') and set_param.select and hasattr(param, 'select'):
            param.select = set_param.select

    @staticmethod
    def _set_appended_items(param: common.Parameter, set_param: ProfileSetParameter) -> None:
        # these append
        if set_param.constraints:
            # Pydantic v2: Avoid setting empty list (min_length=1 validation)
            # Build new list and only assign if non-empty
            new_constraints = list(param.constraints) if param.constraints else []
            new_constraints.extend(set_param.constraints)
            if new_constraints:
                param.constraints = new_constraints
        if set_param.guidelines:
            # Pydantic v2: Avoid setting empty list (min_length=1 validation)
            # Build new list and only assign if non-empty
            new_guidelines = list(param.guidelines) if param.guidelines else []
            new_guidelines.extend(set_param.guidelines)
            if new_guidelines:
                param.guidelines = new_guidelines

    @staticmethod
    def _set_replaced_or_appended_items(param: common.Parameter, set_param: ProfileSetParameter) -> None:
        # these replace or append
        if set_param.props:
            new_props = as_list(param.props)
            names = [prop.name for prop in new_props]
            for prop in set_param.props:
                if prop.name in names:
                    new_props[names.index(prop.name)] = prop
                else:
                    new_props.append(prop)
            param.props = new_props
        if set_param.links:
            new_links = as_list(param.links)
            hrefs = [link.href for link in new_links]
            for link in set_param.links:
                if link.href in hrefs:
                    new_links[hrefs.index(link.href)] = link
                else:
                    new_links.append(link)
            param.links = new_links

    @staticmethod
    def _apply_set_parameter(param: common.Parameter, set_param: ProfileSetParameter) -> None:
        # rules here follow https://pages.nist.gov/OSCAL/concepts/processing/profile-resolution/
        # see 'Modify Phase' and Setting Parameters
        Modify._set_overwrite_items(param, set_param)
        Modify._set_appended_items(param, set_param)
        Modify._set_replaced_or_appended_items(param, set_param)

    def _set_parameter_in_control_or_loose(
        self, set_param: ProfileSetParameter, catalog_interface: CatalogInterface
    ) -> None:
        """
        Find the control with the param_id in it and set the parameter contents.

        It modifies controls in the control_dict not the catalog.
        Parameters are either bound to a control or are 'loose' and bound to the catalog itself.
        """
        param_id = set_param.param_id
        if param_id is None:
            logger.warning(f'SetParameter has no param_id in profile {self._profile.metadata.title}')
            return

        # find the target param in control or the catalog's loose ones, i.e. catalog.params
        control = catalog_interface.get_control_by_param_id(param_id)
        if control:
            params = as_list(control.params)
            param_ids = [param.id for param in params]
            if param_id not in param_ids:
                raise TrestleNotFoundError(f'Param id {param_id} not found in control {control.id}')
            index = param_ids.index(param_id)
            Modify._apply_set_parameter(params[index], set_param)
            control.params = params
            catalog_interface.replace_control(control)
            return

        loose_param = catalog_interface.loose_param_dict.get(param_id, None)
        if loose_param is None:
            logger.warning(f'SetParameter for param_id {param_id} not found in catalog')
            return
        Modify._apply_set_parameter(loose_param, set_param)
        catalog_interface.loose_param_dict[param_id] = loose_param

    def _modify_controls(self, catalog: cat.Catalog) -> cat.Catalog:
        """Modify the controls based on the profile."""
        logger.debug(f'modify specify catalog {catalog.metadata.title} for profile {self._profile.metadata.title}')
        catalog_interface = CatalogInterface(catalog)
        alters: Optional[List[prof.Alter]] = None
        # find the modify and alters
        if self._profile.modify:
            # change all parameter values
            if self._profile.modify.set_parameters and not self._block_params:
                set_param_list = self._profile.modify.set_parameters
                for set_param in set_param_list:
                    self._set_parameter_in_control_or_loose(set_param, catalog_interface)
            alters = self._profile.modify.alters

        # an add with no by-id applies to the control
        # if position is starting it should appear immediately after title
        # if position is ending it should appear at end
        # if not specified it defaults to ending
        # if no by-id then before is treated as starting and after is treated as ending
        if alters is not None:
            title = self._profile.metadata.title
            for alter in alters:
                if alter.control_id is None:
                    logger.warning(f'Alter must have control id specified in profile {title}.')
                    continue
                id_ = alter.control_id
                if alter.removes is not None:
                    logger.warning(f'Alter not supported for removes in profile {title} control {id_}')
                    continue
                # we want a warning about adds even if adds are blocked, as in profile generate
                if alter.adds is None:
                    logger.warning(f'Alter has no adds in profile {title} control {id_}')
                    continue
                if not self._block_adds:
                    for add in alter.adds:
                        control = catalog_interface.get_control(id_)
                        if control is None:
                            logger.warning(
                                f'Alter/Add refers to control {id_} but it is not found in the import '
                                + f'for profile {self._profile.metadata.title}'
                            )
                        else:
                            self._add_to_control(control, add)
                            catalog_interface.replace_control(control)

        if self._change_prose:
            # go through all controls and fix the prose based on param values
            catalog_interface._change_prose_with_param_values(
                self._params_format,
                self._param_rep,
                self.show_value_warnings,
                self._value_assigned_prefix,
                self._value_not_assigned_prefix,
            )

        catalog = catalog_interface.get_catalog()

        # update the original profile metadata with new contents
        # roles and responsible-parties will be pulled in with new uuid's
        # the title simply becomes the title of the current profile - and will get overwritten
        # by any other profiles downstream so that only the final profile title is used
        new_metadata = self._profile.metadata
        new_metadata.title = self._profile.metadata.title
        new_metadata.oscal_version = OSCAL_VERSION

        links: List[common.Link] = []
        for import_ in self._profile.imports:
            if import_.href is None:
                raise TrestleError(f'Profile "{self._profile.metadata.title}" has an import without href.')
            links.append(common.Link(href=import_.href, rel=RESOLUTION_SOURCE))
        new_metadata.links = links

        # move catalog controls from dummy group '' into the catalog
        groups = as_list(catalog.groups)
        for group in groups:
            if not group.id and isinstance(group, cat.Group2):
                catalog.controls = group.controls
                groups.remove(group)
                catalog.groups = none_if_empty(groups)
                break

        catalog.metadata = new_metadata

        return catalog

    def process(self, catalog_iter: Iterator[cat.Catalog]) -> Iterator[cat.Catalog]:
        """Make the modifications to the controls based on the profile."""
        catalog = next(catalog_iter)
        logger.debug(
            f'modify process with catalog {catalog.metadata.title} using profile {self._profile.metadata.title}'
        )
        yield self._modify_controls(catalog)
