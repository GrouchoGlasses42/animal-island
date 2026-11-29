ENTRY(inventory_open)
SECTIONS {
  . = 0x08005000;
  .text : { *(.text.inventory_open) *(.text*) *(.rodata*) }
  /DISCARD/ : { *(.data*) *(.bss*) *(.comment) *(.ARM.*) }
}
