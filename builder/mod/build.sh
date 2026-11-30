#!/bin/sh
# Build the mod blob (Thumb code linked at 0x08005000). Exported entry points are read with nm.
set -e
cd "$(dirname "$0")"
BIN=/opt/devkitpro/devkitARM/bin
$BIN/arm-none-eabi-gcc -mthumb -mcpu=arm7tdmi -Os -ffreestanding -fno-builtin -nostdlib -ffunction-sections \
    -fno-common -Wall -Wextra -o mod.elf -T mod.ld inventory.c save.c world.c rtc.c -lgcc
$BIN/arm-none-eabi-objcopy -O binary mod.elf mod.bin
$BIN/arm-none-eabi-nm mod.elf | grep -E ' T (inventory_open|tick|load_island|save_now|input_hook|vblank_hook|prepare_editor|editor_store)$' > mod.syms
cat mod.syms
ls -la mod.bin
