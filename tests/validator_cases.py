"""Synthetic templates shared by Python tests and the PHP module comparator."""
import json


def node(kind, name, properties=None, children=(), active=True):
    value = {"Type": kind, "Name": name, "Properties": properties or {},
             "Children": dict(enumerate(children))}
    if not active:
        value["Activated"] = "N"
    return value


def template(root, variables=None, parameters=None, constants=None):
    return {"TEMPLATE": {0: root}, "VARIABLES": variables or {},
            "PARAMETERS": parameters or {}, "CONSTANTS": constants or {}}


def machine(initial, target, root_active=True, state_active=True, target_active=True,
            state_name="Existing"):
    transition = node("SetStateActivity", "Go", target, active=target_active)
    state = node("StateActivity", state_name, children=[transition], active=state_active)
    return template(node("StateMachineWorkflowActivity", "Root", initial,
                         [state], active=root_active))


def finding(code, path="", level="error"):
    return {"level": level, "code": code, "path": path}


def ordered(findings):
    return sorted(findings, key=lambda item: (item["path"], item["code"], item["level"]))


def normalize_python(findings):
    return ordered([
        finding(code, path, "error" if level == "ERROR" and active else "warning")
        for level, code, path, active, message in findings
    ])


def cases():
    result = []

    def add(name, value, expected=()):
        result.append({"name": name, "template": value, "expected": ordered(expected)})

    good_initial = {"InitialStateName": "Existing"}
    good_target = {"TargetStateName": "Existing"}
    bad_initial = finding("BAD_INITIAL_STATE")
    bad_target = finding("BAD_STATE_TARGET", "/0/0")
    add("valid_state", machine(good_initial, good_target))
    add("omitted_state_properties", machine({}, {}))
    add("empty_state_names", machine({"InitialStateName": ""}, {"TargetStateName": ""}))
    add("missing_state_names", machine({"InitialStateName": "Missing"}, {"TargetStateName": "Missing"}),
        [bad_initial, bad_target])
    add("numeric_string_state", machine({"InitialStateName": "0"}, {"TargetStateName": "0"}, state_name="0"))

    invalid_values = {"false": False, "true": True, "zero": 0, "integer": 42,
                      "float": 1.5, "null": None, "empty_list": [], "empty_object": {},
                      "list": ["Missing"], "object": {"Name": "Missing"}}
    for name, value in invalid_values.items():
        add("state_type_" + name,
            machine({"InitialStateName": value}, {"TargetStateName": value}),
            [bad_initial, bad_target])

    dormant_initial = finding("BAD_INITIAL_STATE", level="warning")
    dormant_target = finding("BAD_STATE_TARGET", "/0/0", "warning")
    add("disabled_initial_missing", machine({"InitialStateName": "Missing"}, good_target, root_active=False),
        [dormant_initial])
    add("disabled_root_bad_types", machine({"InitialStateName": []}, {"TargetStateName": False}, root_active=False),
        [dormant_initial, dormant_target])
    add("disabled_parent_bad_target", machine(good_initial, {"TargetStateName": ["Missing"]}, state_active=False),
        [dormant_target])
    add("disabled_transition_bad_target", machine(good_initial, {"TargetStateName": None}, target_active=False),
        [dormant_target])
    mixed = node("StateActivity", "Existing", children=[
        node("SetStateActivity", "Live", {"TargetStateName": False}),
        node("SetStateActivity", "Dormant", {"TargetStateName": ["Missing"]}, active=False),
    ])
    add("mixed_transition_activity", template(node("StateMachineWorkflowActivity", "Root", good_initial, [mixed])),
        [bad_target, finding("BAD_STATE_TARGET", "/0/1", "warning")])

    declaration = {"Approver": {"Type": "user"}}

    def expression(text, variables=None, parameters=None, active=True):
        return template(node("SequentialWorkflowActivity", "Root", {"Text": text}, active=active),
                        variables, parameters)

    add("declared_variable", expression("{=Variable:Approver}", variables=declaration))
    add("declared_parameter", expression("{=Variable:Approver}", parameters=declaration))
    for suffix in ("printable", "friendly", "PRINTABLE"):
        add("parameter_legacy_" + suffix,
            expression("{=Variable:Approver_" + suffix + "}", parameters=declaration))
    add("parameter_modifier", expression("{=Variable:Approver > friendly}", parameters=declaration))
    add("parameter_disabled", expression("{=Variable:Approver}", parameters=declaration, active=False))
    add("undeclared_variable", expression("{=Variable:Missing}"), [finding("UNDECLARED_VAR")])
    add("disabled_undeclared_variable", expression("{=Variable:Missing}", active=False),
        [finding("UNDECLARED_VAR", level="warning")])
    add("exact_parameter_precedes_legacy_variable",
        expression("{=Variable:Approver_printable}", variables=declaration,
                   parameters={"Approver_printable": {"Type": "user"}}),
        [finding("UNUSED_VAR", level="warning")])
    add("exact_variable_precedes_legacy_parameter",
        expression("{=Variable:Approver_printable}", variables={"Approver_printable": {"Type": "user"}},
                   parameters=declaration))
    add("variable_legacy", expression("{=Variable:Approver_printable}", variables=declaration))
    add("missing_modifier_variable", expression("{=Variable:Missing_printable}"), [finding("UNDECLARED_VAR")])
    add("declared_constant", template(node("SequentialWorkflowActivity", "Root", {"Text": "{=Constant:Approver}"}),
                                      constants=declaration))
    return result


if __name__ == "__main__":
    print(json.dumps(cases(), ensure_ascii=True, indent=2))
