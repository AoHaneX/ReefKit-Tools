"""Tool catalogue of the Manta Layers MCP server (generated: do not edit, run scripts/sync_mantalayers.py)."""

import json

CONTRACT = 1
SERVER_VERSION = '1.3.0'
TOOLS = json.loads(r'''[
 {
  "name": "mantalayers_info",
  "permission": "read",
  "description": "Version, allowed folders, limits, operations and rules of the Manta Layers interface. Call it first.",
  "input_schema": {
   "additionalProperties": false,
   "properties": {},
   "type": "object"
  }
 },
 {
  "name": "mantalayers_describe_operations",
  "permission": "read",
  "description": "Compact catalogue of the editing operations (parameters, defaults) and the coordinate conventions. Needed to write operations for plan/apply/preview.",
  "input_schema": {
   "additionalProperties": false,
   "properties": {
    "operation": {
     "anyOf": [
      {
       "type": "string"
      },
      {
       "type": "null"
      }
     ],
     "default": null,
     "description": "One operation name (default: all)."
    }
   },
   "type": "object"
  }
 },
 {
  "name": "mantalayers_inspect_project",
  "permission": "read",
  "description": "Metadata of a .manta project: canvas, background, layer and folder counts, animation, template roles, file fingerprint.",
  "input_schema": {
   "additionalProperties": false,
   "properties": {
    "source": {
     "description": "Absolute path (allowed folder).",
     "maxLength": 1024,
     "minLength": 1,
     "type": "string",
     "x-path": "read"
    }
   },
   "required": [
    "source"
   ],
   "type": "object"
  }
 },
 {
  "name": "mantalayers_list_layers",
  "permission": "read",
  "description": "Paginated layers with id, kind, state and visual bounds (z = 0 is the bottom).",
  "input_schema": {
   "additionalProperties": false,
   "properties": {
    "source": {
     "description": "Absolute path (allowed folder).",
     "maxLength": 1024,
     "minLength": 1,
     "type": "string",
     "x-path": "read"
    },
    "offset": {
     "default": 0,
     "minimum": 0,
     "type": "integer"
    },
    "limit": {
     "default": 50,
     "maximum": 200,
     "minimum": 1,
     "type": "integer"
    },
    "kind": {
     "anyOf": [
      {
       "enum": [
        "image",
        "text",
        "shape"
       ],
       "type": "string"
      },
      {
       "type": "null"
      }
     ],
     "default": null
    },
    "folder": {
     "anyOf": [
      {
       "maxLength": 80,
       "minLength": 1,
       "type": "string"
      },
      {
       "type": "null"
      }
     ],
     "default": null,
     "description": "Only the layers of this folder id."
    },
    "name_contains": {
     "anyOf": [
      {
       "maxLength": 200,
       "type": "string"
      },
      {
       "type": "null"
      }
     ],
     "default": null
    }
   },
   "required": [
    "source"
   ],
   "type": "object"
  }
 },
 {
  "name": "mantalayers_get_layer",
  "permission": "read",
  "description": "Full properties of up to 20 layers by id: transform, text, shape, image, animation, edits.",
  "input_schema": {
   "additionalProperties": false,
   "properties": {
    "source": {
     "description": "Absolute path (allowed folder).",
     "maxLength": 1024,
     "minLength": 1,
     "type": "string",
     "x-path": "read"
    },
    "layers": {
     "items": {
      "maxLength": 80,
      "minLength": 1,
      "type": "string"
     },
     "maxItems": 20,
     "minItems": 1,
     "type": "array"
    }
   },
   "required": [
    "source",
    "layers"
   ],
   "type": "object"
  }
 },
 {
  "name": "mantalayers_validate_project",
  "permission": "read",
  "description": "Integrity check: unreadable images, missing resources and fonts, layers outside the canvas, duplicate names.",
  "input_schema": {
   "additionalProperties": false,
   "properties": {
    "source": {
     "description": "Absolute path (allowed folder).",
     "maxLength": 1024,
     "minLength": 1,
     "type": "string",
     "x-path": "read"
    }
   },
   "required": [
    "source"
   ],
   "type": "object"
  }
 },
 {
  "name": "mantalayers_analyze_layout",
  "permission": "read",
  "description": "Layers outside the canvas, margins and overlaps between layers or groups (operations may be previewed unsaved).",
  "input_schema": {
   "additionalProperties": false,
   "properties": {
    "source": {
     "description": "Absolute path (allowed folder).",
     "maxLength": 1024,
     "minLength": 1,
     "type": "string",
     "x-path": "read"
    },
    "operations": {
     "anyOf": [
      {
       "description": "Editing operations applied in order to a copy: objects with an \"op\" (see mantalayers_describe_operations for every operation and its parameters). Unknown properties are refused. Use ref on an operation that creates something and \"@ref\" in later operations to refer to it.",
       "items": {
        "properties": {
         "op": {
          "enum": [
           "add_animation",
           "add_backdrop",
           "add_bullets",
           "add_caption",
           "add_frame",
           "add_image",
           "add_line",
           "add_shape",
           "add_text",
           "add_title",
           "align",
           "connect",
           "create_folder",
           "delete_layers",
           "dissolve_folder",
           "distribute",
           "duplicate_layer",
           "fit_in_box",
           "move",
           "move_folder",
           "place",
           "remove_color",
           "reorder",
           "replace_color",
           "replace_image",
           "replace_text",
           "resize",
           "rotate",
           "set_canvas",
           "trim_transparent",
           "update_folder",
           "update_layer",
           "update_shape",
           "update_text"
          ],
          "type": "string"
         }
        },
        "required": [
         "op"
        ],
        "type": "object"
       },
       "maxItems": 200,
       "type": "array"
      },
      {
       "type": "null"
      }
     ],
     "default": null
    },
    "layers": {
     "anyOf": [
      {
       "items": {
        "maxLength": 80,
        "minLength": 1,
        "type": "string"
       },
       "maxItems": 500,
       "minItems": 1,
       "type": "array"
      },
      {
       "type": "null"
      }
     ],
     "default": null,
     "description": "Layer ids to analyse (default: every visible layer)."
    },
    "groups": {
     "anyOf": [
      {
       "additionalProperties": {
        "items": {
         "maxLength": 80,
         "minLength": 1,
         "type": "string"
        },
        "maxItems": 500,
        "minItems": 1,
        "type": "array"
       },
       "propertyNames": {
        "maxLength": 60,
        "minLength": 1
       },
       "type": "object"
      },
      {
       "type": "null"
      }
     ],
     "default": null,
     "description": "Named groups of layer ids; only overlaps between different groups are reported."
    },
    "min_margin": {
     "anyOf": [
      {
       "maximum": 16384,
       "minimum": 0,
       "type": "number"
      },
      {
       "type": "null"
      }
     ],
     "default": null,
     "description": "Report layers closer than this (px) to a canvas edge."
    }
   },
   "required": [
    "source"
   ],
   "type": "object"
  }
 },
 {
  "name": "mantalayers_measure_text",
  "permission": "read",
  "description": "Visual size of a text with a font, size and shape, before adding it.",
  "input_schema": {
   "additionalProperties": false,
   "properties": {
    "text": {
     "maxLength": 20000,
     "minLength": 1,
     "type": "string"
    },
    "font_family": {
     "default": "Arial",
     "maxLength": 200,
     "minLength": 1,
     "type": "string"
    },
    "font_size": {
     "default": 56,
     "maximum": 300,
     "minimum": 8,
     "type": "integer"
    },
    "character_spacing": {
     "default": 0,
     "maximum": 200,
     "minimum": -50,
     "type": "number"
    },
    "deformation": {
     "default": "straight",
     "enum": [
      "straight",
      "arc",
      "u",
      "u_inverted",
      "custom"
     ],
     "type": "string"
    },
    "curve_intensity": {
     "default": 0,
     "maximum": 100,
     "minimum": -100,
     "type": "number"
    },
    "rotation": {
     "default": 0,
     "maximum": 3600,
     "minimum": -3600,
     "type": "number"
    }
   },
   "required": [
    "text"
   ],
   "type": "object"
  }
 },
 {
  "name": "mantalayers_inspect_animation",
  "permission": "read",
  "description": "Animated layers: frame counts and durations, document duration, number of frames an export would hold.",
  "input_schema": {
   "additionalProperties": false,
   "properties": {
    "source": {
     "description": "Absolute path (allowed folder).",
     "maxLength": 1024,
     "minLength": 1,
     "type": "string",
     "x-path": "read"
    },
    "layer": {
     "anyOf": [
      {
       "maxLength": 80,
       "minLength": 1,
       "type": "string"
      },
      {
       "type": "null"
      }
     ],
     "default": null,
     "description": "One animated layer id (default: all)."
    }
   },
   "required": [
    "source"
   ],
   "type": "object"
  }
 },
 {
  "name": "mantalayers_plan_changes",
  "permission": "read",
  "description": "Simulate a batch of operations on a copy: per-operation result, created layer ids and bounds, warnings, plan_sha256. Writes nothing.",
  "input_schema": {
   "additionalProperties": false,
   "properties": {
    "source": {
     "description": "Absolute path (allowed folder).",
     "maxLength": 1024,
     "minLength": 1,
     "type": "string",
     "x-path": "read"
    },
    "operations": {
     "description": "Editing operations applied in order to a copy: objects with an \"op\" (see mantalayers_describe_operations for every operation and its parameters). Unknown properties are refused. Use ref on an operation that creates something and \"@ref\" in later operations to refer to it.",
     "items": {
      "properties": {
       "op": {
        "enum": [
         "add_animation",
         "add_backdrop",
         "add_bullets",
         "add_caption",
         "add_frame",
         "add_image",
         "add_line",
         "add_shape",
         "add_text",
         "add_title",
         "align",
         "connect",
         "create_folder",
         "delete_layers",
         "dissolve_folder",
         "distribute",
         "duplicate_layer",
         "fit_in_box",
         "move",
         "move_folder",
         "place",
         "remove_color",
         "reorder",
         "replace_color",
         "replace_image",
         "replace_text",
         "resize",
         "rotate",
         "set_canvas",
         "trim_transparent",
         "update_folder",
         "update_layer",
         "update_shape",
         "update_text"
        ],
        "type": "string"
       }
      },
      "required": [
       "op"
      ],
      "type": "object"
     },
     "maxItems": 200,
     "type": "array"
    }
   },
   "required": [
    "source",
    "operations"
   ],
   "type": "object"
  }
 },
 {
  "name": "mantalayers_render_preview",
  "permission": "read",
  "description": "Image of the whole document (or of unsaved operations) from the editor's own renderer, reduced to max_side.",
  "input_schema": {
   "additionalProperties": false,
   "properties": {
    "source": {
     "description": "Absolute path (allowed folder).",
     "maxLength": 1024,
     "minLength": 1,
     "type": "string",
     "x-path": "read"
    },
    "operations": {
     "anyOf": [
      {
       "description": "Editing operations applied in order to a copy: objects with an \"op\" (see mantalayers_describe_operations for every operation and its parameters). Unknown properties are refused. Use ref on an operation that creates something and \"@ref\" in later operations to refer to it.",
       "items": {
        "properties": {
         "op": {
          "enum": [
           "add_animation",
           "add_backdrop",
           "add_bullets",
           "add_caption",
           "add_frame",
           "add_image",
           "add_line",
           "add_shape",
           "add_text",
           "add_title",
           "align",
           "connect",
           "create_folder",
           "delete_layers",
           "dissolve_folder",
           "distribute",
           "duplicate_layer",
           "fit_in_box",
           "move",
           "move_folder",
           "place",
           "remove_color",
           "reorder",
           "replace_color",
           "replace_image",
           "replace_text",
           "resize",
           "rotate",
           "set_canvas",
           "trim_transparent",
           "update_folder",
           "update_layer",
           "update_shape",
           "update_text"
          ],
          "type": "string"
         }
        },
        "required": [
         "op"
        ],
        "type": "object"
       },
       "maxItems": 200,
       "type": "array"
      },
      {
       "type": "null"
      }
     ],
     "default": null,
     "description": "Unsaved operations to preview on a copy (nothing is written)."
    },
    "max_side": {
     "default": 1024,
     "maximum": 2048,
     "minimum": 16,
     "type": "integer"
    },
    "matte": {
     "default": "checker",
     "description": "What shows through transparent pixels in the returned image.",
     "enum": [
      "checker",
      "white",
      "black",
      "none"
     ],
     "type": "string"
    },
    "time_ms": {
     "default": 0,
     "description": "Instant of animated layers.",
     "maximum": 600000,
     "minimum": 0,
     "type": "number"
    }
   },
   "required": [
    "source"
   ],
   "type": "object"
  }
 },
 {
  "name": "mantalayers_render_layer",
  "permission": "read",
  "description": "Image of one layer alone with its transformations (hidden layers too).",
  "input_schema": {
   "additionalProperties": false,
   "properties": {
    "source": {
     "description": "Absolute path (allowed folder).",
     "maxLength": 1024,
     "minLength": 1,
     "type": "string",
     "x-path": "read"
    },
    "operations": {
     "anyOf": [
      {
       "description": "Editing operations applied in order to a copy: objects with an \"op\" (see mantalayers_describe_operations for every operation and its parameters). Unknown properties are refused. Use ref on an operation that creates something and \"@ref\" in later operations to refer to it.",
       "items": {
        "properties": {
         "op": {
          "enum": [
           "add_animation",
           "add_backdrop",
           "add_bullets",
           "add_caption",
           "add_frame",
           "add_image",
           "add_line",
           "add_shape",
           "add_text",
           "add_title",
           "align",
           "connect",
           "create_folder",
           "delete_layers",
           "dissolve_folder",
           "distribute",
           "duplicate_layer",
           "fit_in_box",
           "move",
           "move_folder",
           "place",
           "remove_color",
           "reorder",
           "replace_color",
           "replace_image",
           "replace_text",
           "resize",
           "rotate",
           "set_canvas",
           "trim_transparent",
           "update_folder",
           "update_layer",
           "update_shape",
           "update_text"
          ],
          "type": "string"
         }
        },
        "required": [
         "op"
        ],
        "type": "object"
       },
       "maxItems": 200,
       "type": "array"
      },
      {
       "type": "null"
      }
     ],
     "default": null,
     "description": "Unsaved operations to preview on a copy (nothing is written)."
    },
    "max_side": {
     "default": 1024,
     "maximum": 2048,
     "minimum": 16,
     "type": "integer"
    },
    "matte": {
     "default": "checker",
     "description": "What shows through transparent pixels in the returned image.",
     "enum": [
      "checker",
      "white",
      "black",
      "none"
     ],
     "type": "string"
    },
    "time_ms": {
     "default": 0,
     "description": "Instant of animated layers.",
     "maximum": 600000,
     "minimum": 0,
     "type": "number"
    },
    "layer": {
     "maxLength": 80,
     "minLength": 1,
     "type": "string"
    },
    "crop": {
     "default": true,
     "description": "true: only the layer's visible pixels; false: canvas-sized.",
     "type": "boolean"
    }
   },
   "required": [
    "source",
    "layer"
   ],
   "type": "object"
  }
 },
 {
  "name": "mantalayers_render_region",
  "permission": "read",
  "description": "Image of a rectangle of the canvas, in document pixels.",
  "input_schema": {
   "additionalProperties": false,
   "properties": {
    "source": {
     "description": "Absolute path (allowed folder).",
     "maxLength": 1024,
     "minLength": 1,
     "type": "string",
     "x-path": "read"
    },
    "operations": {
     "anyOf": [
      {
       "description": "Editing operations applied in order to a copy: objects with an \"op\" (see mantalayers_describe_operations for every operation and its parameters). Unknown properties are refused. Use ref on an operation that creates something and \"@ref\" in later operations to refer to it.",
       "items": {
        "properties": {
         "op": {
          "enum": [
           "add_animation",
           "add_backdrop",
           "add_bullets",
           "add_caption",
           "add_frame",
           "add_image",
           "add_line",
           "add_shape",
           "add_text",
           "add_title",
           "align",
           "connect",
           "create_folder",
           "delete_layers",
           "dissolve_folder",
           "distribute",
           "duplicate_layer",
           "fit_in_box",
           "move",
           "move_folder",
           "place",
           "remove_color",
           "reorder",
           "replace_color",
           "replace_image",
           "replace_text",
           "resize",
           "rotate",
           "set_canvas",
           "trim_transparent",
           "update_folder",
           "update_layer",
           "update_shape",
           "update_text"
          ],
          "type": "string"
         }
        },
        "required": [
         "op"
        ],
        "type": "object"
       },
       "maxItems": 200,
       "type": "array"
      },
      {
       "type": "null"
      }
     ],
     "default": null,
     "description": "Unsaved operations to preview on a copy (nothing is written)."
    },
    "max_side": {
     "default": 1024,
     "maximum": 2048,
     "minimum": 16,
     "type": "integer"
    },
    "matte": {
     "default": "checker",
     "description": "What shows through transparent pixels in the returned image.",
     "enum": [
      "checker",
      "white",
      "black",
      "none"
     ],
     "type": "string"
    },
    "time_ms": {
     "default": 0,
     "description": "Instant of animated layers.",
     "maximum": 600000,
     "minimum": 0,
     "type": "number"
    },
    "x": {
     "type": "number"
    },
    "y": {
     "type": "number"
    },
    "width": {
     "exclusiveMinimum": 0,
     "type": "number"
    },
    "height": {
     "exclusiveMinimum": 0,
     "type": "number"
    }
   },
   "required": [
    "source",
    "x",
    "y",
    "width",
    "height"
   ],
   "type": "object"
  }
 },
 {
  "name": "mantalayers_apply_changes",
  "permission": "write",
  "description": "Apply a planned batch and write it as a NEW .manta file (the source is never modified). Needs expected_source_sha256 and confirm=true, after the user agreed to the plan.",
  "input_schema": {
   "additionalProperties": false,
   "properties": {
    "source": {
     "description": "Absolute path (allowed folder).",
     "maxLength": 1024,
     "minLength": 1,
     "type": "string",
     "x-path": "read"
    },
    "operations": {
     "description": "Editing operations applied in order to a copy: objects with an \"op\" (see mantalayers_describe_operations for every operation and its parameters). Unknown properties are refused. Use ref on an operation that creates something and \"@ref\" in later operations to refer to it.",
     "items": {
      "properties": {
       "op": {
        "enum": [
         "add_animation",
         "add_backdrop",
         "add_bullets",
         "add_caption",
         "add_frame",
         "add_image",
         "add_line",
         "add_shape",
         "add_text",
         "add_title",
         "align",
         "connect",
         "create_folder",
         "delete_layers",
         "dissolve_folder",
         "distribute",
         "duplicate_layer",
         "fit_in_box",
         "move",
         "move_folder",
         "place",
         "remove_color",
         "reorder",
         "replace_color",
         "replace_image",
         "replace_text",
         "resize",
         "rotate",
         "set_canvas",
         "trim_transparent",
         "update_folder",
         "update_layer",
         "update_shape",
         "update_text"
        ],
        "type": "string"
       }
      },
      "required": [
       "op"
      ],
      "type": "object"
     },
     "maxItems": 200,
     "type": "array"
    },
    "expected_source_sha256": {
     "description": "sha256 of the source given by mantalayers_plan_changes: refused if the file changed since.",
     "pattern": "^[0-9a-f]{64}$",
     "type": "string"
    },
    "plan_sha256": {
     "anyOf": [
      {
       "pattern": "^[0-9a-f]{64}$",
       "type": "string"
      },
      {
       "type": "null"
      }
     ],
     "default": null,
     "description": "plan_sha256 of the plan the user saw: refused if the operations differ."
    },
    "output": {
     "anyOf": [
      {
       "description": "Absolute path of a NEW file.",
       "maxLength": 1024,
       "minLength": 1,
       "type": "string",
       "x-path": "write"
      },
      {
       "type": "null"
      }
     ],
     "default": null,
     "description": "New .manta file (default: <name>-v2.manta next to the source)."
    },
    "confirm": {
     "default": false,
     "description": "false (default): only describe what would be written. true: write, after the user has seen the plan and agreed.",
     "type": "boolean"
    }
   },
   "required": [
    "source",
    "operations",
    "expected_source_sha256"
   ],
   "type": "object"
  }
 },
 {
  "name": "mantalayers_create_project",
  "permission": "write",
  "description": "Create a new .manta project (size, background, optional template and operations). Needs confirm=true.",
  "input_schema": {
   "additionalProperties": false,
   "properties": {
    "output": {
     "description": "Absolute path of a NEW file.",
     "maxLength": 1024,
     "minLength": 1,
     "type": "string",
     "x-path": "write"
    },
    "width": {
     "default": 1280,
     "maximum": 16384,
     "minimum": 1,
     "type": "integer"
    },
    "height": {
     "default": 720,
     "maximum": 16384,
     "minimum": 1,
     "type": "integer"
    },
    "background": {
     "anyOf": [
      {
       "pattern": "^#[0-9a-fA-F]{6}$",
       "type": "string"
      },
      {
       "enum": [
        "transparent",
        "white",
        "black"
       ],
       "type": "string"
      }
     ],
     "default": "transparent"
    },
    "template": {
     "anyOf": [
      {
       "description": "Absolute path (allowed folder).",
       "maxLength": 1024,
       "minLength": 1,
       "type": "string",
       "x-path": "read"
      },
      {
       "type": "null"
      }
     ],
     "default": null,
     "description": "A .manta project used as the starting point (copied)."
    },
    "operations": {
     "default": [],
     "description": "Editing operations applied in order to a copy: objects with an \"op\" (see mantalayers_describe_operations for every operation and its parameters). Unknown properties are refused. Use ref on an operation that creates something and \"@ref\" in later operations to refer to it.",
     "items": {
      "properties": {
       "op": {
        "enum": [
         "add_animation",
         "add_backdrop",
         "add_bullets",
         "add_caption",
         "add_frame",
         "add_image",
         "add_line",
         "add_shape",
         "add_text",
         "add_title",
         "align",
         "connect",
         "create_folder",
         "delete_layers",
         "dissolve_folder",
         "distribute",
         "duplicate_layer",
         "fit_in_box",
         "move",
         "move_folder",
         "place",
         "remove_color",
         "reorder",
         "replace_color",
         "replace_image",
         "replace_text",
         "resize",
         "rotate",
         "set_canvas",
         "trim_transparent",
         "update_folder",
         "update_layer",
         "update_shape",
         "update_text"
        ],
        "type": "string"
       }
      },
      "required": [
       "op"
      ],
      "type": "object"
     },
     "maxItems": 200,
     "type": "array"
    },
    "confirm": {
     "default": false,
     "description": "false (default): only describe what would be written. true: write, after the user has seen the plan and agreed.",
     "type": "boolean"
    }
   },
   "required": [
    "output"
   ],
   "type": "object"
  }
 },
 {
  "name": "mantalayers_save_preview",
  "permission": "write",
  "description": "Write a preview (document, layer or region) as a PNG in an allowed folder. Needs confirm=true.",
  "input_schema": {
   "additionalProperties": false,
   "properties": {
    "source": {
     "description": "Absolute path (allowed folder).",
     "maxLength": 1024,
     "minLength": 1,
     "type": "string",
     "x-path": "read"
    },
    "operations": {
     "anyOf": [
      {
       "description": "Editing operations applied in order to a copy: objects with an \"op\" (see mantalayers_describe_operations for every operation and its parameters). Unknown properties are refused. Use ref on an operation that creates something and \"@ref\" in later operations to refer to it.",
       "items": {
        "properties": {
         "op": {
          "enum": [
           "add_animation",
           "add_backdrop",
           "add_bullets",
           "add_caption",
           "add_frame",
           "add_image",
           "add_line",
           "add_shape",
           "add_text",
           "add_title",
           "align",
           "connect",
           "create_folder",
           "delete_layers",
           "dissolve_folder",
           "distribute",
           "duplicate_layer",
           "fit_in_box",
           "move",
           "move_folder",
           "place",
           "remove_color",
           "reorder",
           "replace_color",
           "replace_image",
           "replace_text",
           "resize",
           "rotate",
           "set_canvas",
           "trim_transparent",
           "update_folder",
           "update_layer",
           "update_shape",
           "update_text"
          ],
          "type": "string"
         }
        },
        "required": [
         "op"
        ],
        "type": "object"
       },
       "maxItems": 200,
       "type": "array"
      },
      {
       "type": "null"
      }
     ],
     "default": null,
     "description": "Unsaved operations to preview on a copy (nothing is written)."
    },
    "max_side": {
     "default": 1024,
     "maximum": 2048,
     "minimum": 16,
     "type": "integer"
    },
    "matte": {
     "default": "checker",
     "description": "What shows through transparent pixels in the returned image.",
     "enum": [
      "checker",
      "white",
      "black",
      "none"
     ],
     "type": "string"
    },
    "time_ms": {
     "default": 0,
     "description": "Instant of animated layers.",
     "maximum": 600000,
     "minimum": 0,
     "type": "number"
    },
    "output": {
     "description": "Absolute path of a NEW file.",
     "maxLength": 1024,
     "minLength": 1,
     "type": "string",
     "x-path": "write"
    },
    "layer": {
     "anyOf": [
      {
       "maxLength": 80,
       "minLength": 1,
       "type": "string"
      },
      {
       "type": "null"
      }
     ],
     "default": null
    },
    "region": {
     "anyOf": [
      {
       "additionalProperties": {
        "type": "number"
       },
       "propertyNames": {
        "enum": [
         "x",
         "y",
         "width",
         "height"
        ]
       },
       "type": "object"
      },
      {
       "type": "null"
      }
     ],
     "default": null
    },
    "confirm": {
     "default": false,
     "description": "false (default): only describe what would be written. true: write, after the user has seen the plan and agreed.",
     "type": "boolean"
    }
   },
   "required": [
    "source",
    "output"
   ],
   "type": "object"
  }
 },
 {
  "name": "mantalayers_export_project",
  "permission": "write",
  "description": "Export the document as PNG, JPEG, WebP, or animated GIF/APNG into a new file. Needs confirm=true.",
  "input_schema": {
   "additionalProperties": false,
   "properties": {
    "source": {
     "description": "Absolute path (allowed folder).",
     "maxLength": 1024,
     "minLength": 1,
     "type": "string",
     "x-path": "read"
    },
    "operations": {
     "anyOf": [
      {
       "description": "Editing operations applied in order to a copy: objects with an \"op\" (see mantalayers_describe_operations for every operation and its parameters). Unknown properties are refused. Use ref on an operation that creates something and \"@ref\" in later operations to refer to it.",
       "items": {
        "properties": {
         "op": {
          "enum": [
           "add_animation",
           "add_backdrop",
           "add_bullets",
           "add_caption",
           "add_frame",
           "add_image",
           "add_line",
           "add_shape",
           "add_text",
           "add_title",
           "align",
           "connect",
           "create_folder",
           "delete_layers",
           "dissolve_folder",
           "distribute",
           "duplicate_layer",
           "fit_in_box",
           "move",
           "move_folder",
           "place",
           "remove_color",
           "reorder",
           "replace_color",
           "replace_image",
           "replace_text",
           "resize",
           "rotate",
           "set_canvas",
           "trim_transparent",
           "update_folder",
           "update_layer",
           "update_shape",
           "update_text"
          ],
          "type": "string"
         }
        },
        "required": [
         "op"
        ],
        "type": "object"
       },
       "maxItems": 200,
       "type": "array"
      },
      {
       "type": "null"
      }
     ],
     "default": null
    },
    "output": {
     "description": "Absolute path of a NEW file.",
     "maxLength": 1024,
     "minLength": 1,
     "type": "string",
     "x-path": "write"
    },
    "format": {
     "anyOf": [
      {
       "enum": [
        "png",
        "jpeg",
        "webp",
        "gif",
        "apng"
       ],
       "type": "string"
      },
      {
       "type": "null"
      }
     ],
     "default": null,
     "description": "Default: from the extension. apng needs a .png name."
    },
    "time_ms": {
     "default": 0,
     "maximum": 600000,
     "minimum": 0,
     "type": "number"
    },
    "confirm": {
     "default": false,
     "description": "false (default): only describe what would be written. true: write, after the user has seen the plan and agreed.",
     "type": "boolean"
    }
   },
   "required": [
    "source",
    "output"
   ],
   "type": "object"
  }
 },
 {
  "name": "mantalayers_export_layers",
  "permission": "write",
  "description": "Export selected layers one by one as PNG or WebP files. Needs confirm=true.",
  "input_schema": {
   "additionalProperties": false,
   "properties": {
    "source": {
     "description": "Absolute path (allowed folder).",
     "maxLength": 1024,
     "minLength": 1,
     "type": "string",
     "x-path": "read"
    },
    "layers": {
     "items": {
      "maxLength": 80,
      "minLength": 1,
      "type": "string"
     },
     "maxItems": 100,
     "minItems": 1,
     "type": "array"
    },
    "operations": {
     "anyOf": [
      {
       "description": "Editing operations applied in order to a copy: objects with an \"op\" (see mantalayers_describe_operations for every operation and its parameters). Unknown properties are refused. Use ref on an operation that creates something and \"@ref\" in later operations to refer to it.",
       "items": {
        "properties": {
         "op": {
          "enum": [
           "add_animation",
           "add_backdrop",
           "add_bullets",
           "add_caption",
           "add_frame",
           "add_image",
           "add_line",
           "add_shape",
           "add_text",
           "add_title",
           "align",
           "connect",
           "create_folder",
           "delete_layers",
           "dissolve_folder",
           "distribute",
           "duplicate_layer",
           "fit_in_box",
           "move",
           "move_folder",
           "place",
           "remove_color",
           "reorder",
           "replace_color",
           "replace_image",
           "replace_text",
           "resize",
           "rotate",
           "set_canvas",
           "trim_transparent",
           "update_folder",
           "update_layer",
           "update_shape",
           "update_text"
          ],
          "type": "string"
         }
        },
        "required": [
         "op"
        ],
        "type": "object"
       },
       "maxItems": 200,
       "type": "array"
      },
      {
       "type": "null"
      }
     ],
     "default": null
    },
    "output_dir": {
     "description": "Absolute folder for the results.",
     "maxLength": 1024,
     "minLength": 1,
     "type": "string",
     "x-path": "write"
    },
    "format": {
     "default": "png",
     "enum": [
      "png",
      "webp"
     ],
     "type": "string"
    },
    "crop": {
     "default": true,
     "description": "true: only the visible pixels of each layer; false: canvas-sized.",
     "type": "boolean"
    },
    "confirm": {
     "default": false,
     "description": "false (default): only describe what would be written. true: write, after the user has seen the plan and agreed.",
     "type": "boolean"
    }
   },
   "required": [
    "source",
    "layers",
    "output_dir"
   ],
   "type": "object"
  }
 },
 {
  "name": "mantalayers_generate_variants",
  "permission": "write",
  "description": "From one project, write up to 10 independent variants (each its own operations), optionally with a PNG each. Needs confirm=true.",
  "input_schema": {
   "$defs": {
    "Variant": {
     "additionalProperties": false,
     "properties": {
      "name": {
       "pattern": "^[A-Za-z0-9_.\\- ]{1,60}$",
       "type": "string"
      },
      "operations": {
       "description": "Editing operations applied in order to a copy: objects with an \"op\" (see mantalayers_describe_operations for every operation and its parameters). Unknown properties are refused. Use ref on an operation that creates something and \"@ref\" in later operations to refer to it.",
       "items": {
        "properties": {
         "op": {
          "enum": [
           "add_animation",
           "add_backdrop",
           "add_bullets",
           "add_caption",
           "add_frame",
           "add_image",
           "add_line",
           "add_shape",
           "add_text",
           "add_title",
           "align",
           "connect",
           "create_folder",
           "delete_layers",
           "dissolve_folder",
           "distribute",
           "duplicate_layer",
           "fit_in_box",
           "move",
           "move_folder",
           "place",
           "remove_color",
           "reorder",
           "replace_color",
           "replace_image",
           "replace_text",
           "resize",
           "rotate",
           "set_canvas",
           "trim_transparent",
           "update_folder",
           "update_layer",
           "update_shape",
           "update_text"
          ],
          "type": "string"
         }
        },
        "required": [
         "op"
        ],
        "type": "object"
       },
       "maxItems": 200,
       "type": "array"
      }
     },
     "required": [
      "name",
      "operations"
     ],
     "type": "object"
    }
   },
   "additionalProperties": false,
   "properties": {
    "source": {
     "description": "Absolute path (allowed folder).",
     "maxLength": 1024,
     "minLength": 1,
     "type": "string",
     "x-path": "read"
    },
    "variants": {
     "items": {
      "$ref": "#/$defs/Variant"
     },
     "maxItems": 10,
     "minItems": 1,
     "type": "array"
    },
    "output_dir": {
     "description": "Absolute folder for the results.",
     "maxLength": 1024,
     "minLength": 1,
     "type": "string",
     "x-path": "write"
    },
    "export_png": {
     "default": false,
     "description": "Also write a PNG of each variant.",
     "type": "boolean"
    },
    "confirm": {
     "default": false,
     "description": "false (default): only describe what would be written. true: write, after the user has seen the plan and agreed.",
     "type": "boolean"
    }
   },
   "required": [
    "source",
    "variants",
    "output_dir"
   ],
   "type": "object"
  }
 }
]''')
