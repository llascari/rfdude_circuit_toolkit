# Adapted from the documentation of ezdxf, "dxf2code": https://ezdxf.mozman.at/docs/addons/dxf2code.html
# ezdxf: Copyright (c) 2020 Manfred Moitzi, MIT licence, see LICENSE.ezdxf; https://github.com/mozman/ezdxf
import ezdxf
from ezdxf.addons.dxf2code import entities_to_code, block_to_code

#doc = ezdxf.readfile('original.dxf')
doc = ezdxf.readfile('dxf_output/linebox.dxf')
msp = doc.modelspace()
source = entities_to_code(msp)

# create source code for a block definition
#my_block=doc.blocks.new('MyBlock')
#block_source = block_to_code(doc.blocks['MyBlock'])

# merge source code objects
#source.merge(block_source)

with open('py_output/source.py', mode='wt') as f:
    f.write(source.import_str())
    f.write('\n\n')
    f.write(source.code_str())
    f.write('\n')
