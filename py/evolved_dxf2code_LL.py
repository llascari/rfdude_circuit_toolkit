"""DXF to python wrapper util using ezdxf libs"""
#LL 202603xx
# using this as an excuse to learn some python libs and hack some stuff 
#together.
## grown from the dxf2code example in the documentation of ezdxf (MIT, see LICENSE.ezdxf)
## this one uses ezdxf to read a dxf and decompose it into ezdxf python calls and save it out again

import ezdxf
from ezdxf.addons.dxf2code import entities_to_code, block_to_code
import tkinter as tk
from tkinter import filedialog
import os


#file dialog stuff
# Create the root window and hide it
root = tk.Tk()
root.withdraw()
start = os.path.abspath("assets")

# Single file selection
#file_path = filedialog.askopenfilename(
#    title="Select a File",
#    filetypes=[("DXF files","*.dxf"),("Images", "*.png *.jpg *.jpeg"), ("All Files", "*.*")]
#)
file_path = filedialog.askopenfilename(
    title="Select a File",
    filetypes=[("DXF files","*.dxf")]
)

#thanks to stack overflow (https://stackoverflow.com/questions/3548673/how-can-i-replace-or-strip-an-extension-from-a-filename-in-python) 
print("Selected file:", file_path)
file_base=file_path.rsplit(".",1)[0]
print("path and file basename=",file_base)
file_py=file_base+"_ezdxf_snippet_"+".py"

print("py file output=",file_py)


#doc = ezdxf.readfile('original.dxf')
#doc = ezdxf.readfile('dxf_output/linebox.dxf')
doc = ezdxf.readfile(file_path)
msp = doc.modelspace()
source = entities_to_code(msp)

# create source code for a block definitio_
#my_block=doc.blocks.new('MyBlock')
#block_source = block_to_code(doc.blocks['MyBlock'])

# merge source code objects
#source.merge(block_source)


## In theory, this output python snippet could be parsed and replaced
## with coordinate variables to recreate a parameterized input to 
## morph the synthesized geometry
#with open('py_output/source.py', mode='wt') as f:
with open(file_py, mode='wt') as f:
        f.write(source.import_str())
        f.write('\n\n')
        f.write(source.code_str())
        f.write('\n')
