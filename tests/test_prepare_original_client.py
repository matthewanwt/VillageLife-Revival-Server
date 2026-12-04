import struct
import tempfile
import unittest
import zipfile
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from prepare_original_client import (GEM_FEEDBACK_CAVE_VADDR,
                                      GEM_FEEDBACK_CAVE_FILESZ,
                                      GEM_FEEDBACK_CURRENCY_STR_VADDR,
                                      GEM_FEEDBACK_PATCH_GEMAMOUNT,
                                      GEM_FEEDBACK_PATCH_ORIGINAL,
                                      GEM_FEEDBACK_PATCH_PATCHED,
                                      GEM_FEEDBACK_TRAMPOLINE,
                                      GEM_PURCHASE_BRANCH,
                                      GEM_PURCHASE_BRANCH_ORIGINAL,
                                      GEM_PURCHASE_BRANCH_PATCHED,
                                      GEM_PURCHASE_CALL,
                                      GEM_PURCHASE_CALL_ORIGINAL,
                                      GEM_PURCHASE_CALL_PATCHED,
                                      GEM_PURCHASE_STATE,
                                      GEM_PURCHASE_STATE_ORIGINAL,
                                      GEM_PURCHASE_STATE_PATCHED,
                                      GEM_SALE_UPDATE, GEM_SALE_UPDATE_ORIGINAL,
                                      GEM_SALE_UPDATE_PATCHED, GEM_SCREEN_OPENER,
                                      GEM_SCREEN_OPENER_ORIGINAL,
                                      GEM_SCREEN_OPENER_PATCHED,
                                      INVENTORY_REFRESH_THROTTLE,
                                      INVENTORY_REFRESH_THROTTLE_ORIGINAL,
                                      INVENTORY_REFRESH_THROTTLE_PATCHED, PATCHES,
                                      add_gem_purchase_feedback,
                                      enable_inventory_refresh_every_purchase,
                                      make_unsigned, neutralize_gem_sale_update,
                                      neutralize_gem_screen, patch_library,
                                      redirect_gem_purchase, unpack_game)

def _branch_target(data,offset):
    word=struct.unpack_from('<I',data,offset)[0]
    assert (word >> 24) == 0xEB, f'not a BL: {word:#010x}'
    imm=word & 0xFFFFFF
    if imm & 0x800000:imm-=0x1000000
    return (offset+8+imm*4) & 0xFFFFFFFF

def _synthetic_library():
    """Build a minimal synthetic ELF that resembles the shipped ARM library."""
    data=bytearray(GEM_FEEDBACK_CAVE_FILESZ+0x100)
    data[:4]=b'\x7fELF'
    data[4]=1                       # ELFCLASS32
    data[5]=1                       # ELFDATA2LSB
    struct.pack_into('<I',data,0x1C,0x34)   # e_phoff
    struct.pack_into('<H',data,0x2A,32)     # e_phentsize
    struct.pack_into('<H',data,0x2C,3)      # e_phnum
    ph2=0x34+2*32
    struct.pack_into('<IIIIIIII',data,ph2,1,0,0,0,
                     GEM_FEEDBACK_CAVE_VADDR,GEM_FEEDBACK_CAVE_VADDR,5,0x1000)
    # Endpoint strings live well clear of the ELF header and the code cave.
    endpoints=b'**'.join(old+b'\x00' for old in PATCHES)
    data[0x1000:0x1000+len(endpoints)]=endpoints
    return data

def _set_patch_sites(data):
    struct.pack_into('<I',data,GEM_SCREEN_OPENER,GEM_SCREEN_OPENER_ORIGINAL)
    struct.pack_into('<I',data,GEM_SALE_UPDATE,GEM_SALE_UPDATE_ORIGINAL)
    struct.pack_into('<I',data,GEM_PURCHASE_CALL,GEM_PURCHASE_CALL_ORIGINAL)
    struct.pack_into('<I',data,GEM_PURCHASE_BRANCH,GEM_PURCHASE_BRANCH_ORIGINAL)
    struct.pack_into('<I',data,GEM_PURCHASE_STATE,GEM_PURCHASE_STATE_ORIGINAL)
    struct.pack_into('<I',data,INVENTORY_REFRESH_THROTTLE,
                     INVENTORY_REFRESH_THROTTLE_ORIGINAL)
    struct.pack_into('<I',data,GEM_FEEDBACK_PATCH_GEMAMOUNT,
                     GEM_FEEDBACK_PATCH_ORIGINAL)

class PreparationTests(unittest.TestCase):
    def test_local_patch_rejects_unknown_client(self):
        with self.assertRaises(ValueError):patch_library(b'not the game',gem_screen_inert=False)
    def test_faithful_endpoint_replacement_and_original_unchanged(self):
        original=b'ABCD'+b'**'.join(old+b'\x00' for old in PATCHES)+b'EF'
        updated=patch_library(original,gem_screen_inert=False,local_gem_purchases=False)
        self.assertEqual(len(original),len(updated))
        for old,new in PATCHES.items():
            self.assertNotIn(old+b'\0',updated)
            self.assertIn(new+b'\0'*(len(old)-len(new)+1),updated)
        self.assertNotEqual(original,updated)
    def test_default_preparation_keeps_authored_gem_instructions(self):
        # The signed sale window is supplied by the server, so the client must
        # keep its real gem-screen opener and banner updater.  Only the opt-in
        # diagnostic path may stub them.
        library=bytearray(max(GEM_SALE_UPDATE,INVENTORY_REFRESH_THROTTLE)+8)
        endpoints=b'**'.join(old+b'\x00' for old in PATCHES)
        library[:len(endpoints)]=endpoints
        struct.pack_into('<I',library,GEM_SCREEN_OPENER,GEM_SCREEN_OPENER_ORIGINAL)
        struct.pack_into('<I',library,GEM_SALE_UPDATE,GEM_SALE_UPDATE_ORIGINAL)
        struct.pack_into('<I',library,GEM_PURCHASE_CALL,GEM_PURCHASE_CALL_ORIGINAL)
        struct.pack_into('<I',library,GEM_PURCHASE_BRANCH,
                         GEM_PURCHASE_BRANCH_ORIGINAL)
        struct.pack_into('<I',library,GEM_PURCHASE_STATE,GEM_PURCHASE_STATE_ORIGINAL)
        struct.pack_into('<I',library,INVENTORY_REFRESH_THROTTLE,
                         INVENTORY_REFRESH_THROTTLE_ORIGINAL)
        prepared=patch_library(bytes(library), local_gem_purchases=False)
        self.assertEqual(struct.unpack_from('<I',prepared,GEM_SCREEN_OPENER)[0],
                         GEM_SCREEN_OPENER_ORIGINAL)
        self.assertEqual(struct.unpack_from('<I',prepared,GEM_SALE_UPDATE)[0],
                         GEM_SALE_UPDATE_ORIGINAL)
    def test_default_preparation_redirects_gem_offers_to_the_server(self):
        library=_synthetic_library()
        _set_patch_sites(library)
        prepared=patch_library(bytes(library))
        self.assertEqual(struct.unpack_from('<I',prepared,GEM_PURCHASE_CALL)[0],
                         GEM_PURCHASE_CALL_PATCHED)
        self.assertEqual(struct.unpack_from('<I',prepared,GEM_PURCHASE_BRANCH)[0],
                         GEM_PURCHASE_BRANCH_PATCHED)
        self.assertEqual(struct.unpack_from('<I',prepared,GEM_PURCHASE_STATE)[0],
                         GEM_PURCHASE_STATE_PATCHED)
        self.assertEqual(struct.unpack_from('<I',prepared,
                                             INVENTORY_REFRESH_THROTTLE)[0],
                         INVENTORY_REFRESH_THROTTLE_PATCHED)
        # The feedback hook must branch into the mapped code cave.
        self.assertEqual(struct.unpack_from('<I',prepared,
                                            GEM_FEEDBACK_PATCH_GEMAMOUNT)[0],
                         GEM_FEEDBACK_PATCH_PATCHED)
        self.assertEqual(_branch_target(prepared,GEM_FEEDBACK_PATCH_GEMAMOUNT),
                         GEM_FEEDBACK_CAVE_VADDR)
        ph2=0x34+2*32
        self.assertEqual(struct.unpack_from('<I',prepared,ph2+0x10)[0],
                         GEM_FEEDBACK_CAVE_FILESZ)
        self.assertEqual(struct.unpack_from('<I',prepared,ph2+0x14)[0],
                         GEM_FEEDBACK_CAVE_FILESZ)
        self.assertEqual(prepared[GEM_FEEDBACK_CAVE_VADDR:
                                  GEM_FEEDBACK_CAVE_VADDR+len(GEM_FEEDBACK_TRAMPOLINE)],
                         GEM_FEEDBACK_TRAMPOLINE)
    def test_gem_purchase_feedback_requires_the_known_build(self):
        library=_synthetic_library()
        _set_patch_sites(library)
        # Wrong hook instruction.
        wrong=bytearray(library)
        struct.pack_into('<I',wrong,GEM_FEEDBACK_PATCH_GEMAMOUNT,0xDEADBEEF)
        with self.assertRaisesRegex(ValueError,'Unsupported client build at'):
            add_gem_purchase_feedback(bytes(wrong))
        # Non-zero code cave.
        dirty=bytearray(library)
        dirty[GEM_FEEDBACK_CAVE_VADDR]=0xFF
        with self.assertRaisesRegex(ValueError,'cave region not zero'):
            add_gem_purchase_feedback(bytes(dirty))
        # Wrong PT_LOAD[2] extent.
        drift=bytearray(library)
        struct.pack_into('<I',drift,0x34+2*32+0x10,0x500000)
        with self.assertRaisesRegex(ValueError,r'PT_LOAD\[2\] mismatch'):
            add_gem_purchase_feedback(bytes(drift))
        # Not an ELF at all.
        with self.assertRaisesRegex(ValueError,'not an ELF file'):
            add_gem_purchase_feedback(b'\x00'*0x60e100)
        # Too small to hold an ELF header.
        with self.assertRaisesRegex(ValueError,'too small'):
            add_gem_purchase_feedback(b'\x00'*16)
    def test_gem_purchase_feedback_branch_and_trampoline_are_consistent(self):
        pc=GEM_FEEDBACK_PATCH_GEMAMOUNT+8
        imm=((GEM_FEEDBACK_CAVE_VADDR-pc)>>2)&0xFFFFFF
        self.assertEqual(GEM_FEEDBACK_PATCH_PATCHED,0xEB000000|imm)
        offset=GEM_FEEDBACK_CURRENCY_STR_VADDR-GEM_FEEDBACK_CAVE_VADDR
        self.assertEqual(GEM_FEEDBACK_TRAMPOLINE[offset:offset+12],
                         b'CurrencyBuy\0')
        self.assertLessEqual(len(GEM_FEEDBACK_TRAMPOLINE),
                             GEM_FEEDBACK_CAVE_FILESZ-GEM_FEEDBACK_CAVE_VADDR)
    def test_inventory_refresh_throttle_patch_requires_the_known_build(self):
        library=bytearray(max(GEM_SALE_UPDATE,INVENTORY_REFRESH_THROTTLE)+8)
        struct.pack_into('<I',library,INVENTORY_REFRESH_THROTTLE,
                         INVENTORY_REFRESH_THROTTLE_ORIGINAL)
        patched=enable_inventory_refresh_every_purchase(bytes(library))
        self.assertEqual(struct.unpack_from('<I',patched,
                                            INVENTORY_REFRESH_THROTTLE)[0],
                         INVENTORY_REFRESH_THROTTLE_PATCHED)
        with self.assertRaisesRegex(ValueError,'Unsupported client build'):
            enable_inventory_refresh_every_purchase(
                bytearray(max(GEM_SALE_UPDATE,INVENTORY_REFRESH_THROTTLE)+8))
        with self.assertRaisesRegex(ValueError,'too small'):
            enable_inventory_refresh_every_purchase(b'\x00'*16)
    def test_gem_purchase_redirect_requires_the_known_build(self):
        with self.assertRaisesRegex(ValueError,'Unsupported client build'):
            redirect_gem_purchase(bytearray(max(GEM_SALE_UPDATE,INVENTORY_REFRESH_THROTTLE)+8))
        with self.assertRaisesRegex(ValueError,'too small'):
            redirect_gem_purchase(b'\x00'*16)
    def test_gem_screen_entry_becomes_an_immediate_return(self):
        library=bytearray(GEM_SCREEN_OPENER+8)
        struct.pack_into('<I',library,GEM_SCREEN_OPENER,GEM_SCREEN_OPENER_ORIGINAL)
        patched=neutralize_gem_screen(bytes(library))
        self.assertEqual(len(patched),len(library))
        self.assertEqual(struct.unpack_from('<I',patched,GEM_SCREEN_OPENER)[0],
                         GEM_SCREEN_OPENER_PATCHED)
        self.assertEqual(patched[GEM_SCREEN_OPENER+4:],library[GEM_SCREEN_OPENER+4:])
    def test_gem_screen_patch_requires_the_known_build(self):
        with self.assertRaisesRegex(ValueError,'Unsupported client build'):
            neutralize_gem_screen(bytearray(GEM_SCREEN_OPENER+8))
        with self.assertRaisesRegex(ValueError,'too small'):
            neutralize_gem_screen(b'\x00'*16)
    def test_gem_sale_update_becomes_an_immediate_return(self):
        library=bytearray(GEM_SALE_UPDATE+8)
        struct.pack_into('<I',library,GEM_SALE_UPDATE,GEM_SALE_UPDATE_ORIGINAL)
        patched=neutralize_gem_sale_update(bytes(library))
        self.assertEqual(len(patched),len(library))
        self.assertEqual(struct.unpack_from('<I',patched,GEM_SALE_UPDATE)[0],
                         GEM_SALE_UPDATE_PATCHED)
        self.assertEqual(patched[GEM_SALE_UPDATE+4:],library[GEM_SALE_UPDATE+4:])
    def test_gem_sale_patch_requires_the_known_build(self):
        with self.assertRaisesRegex(ValueError,'Unsupported client build'):
            neutralize_gem_sale_update(bytearray(GEM_SALE_UPDATE+8))
        with self.assertRaisesRegex(ValueError,'too small'):
            neutralize_gem_sale_update(b'\x00'*16)
    def test_xapk_extraction_and_modified_copy(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);xapk=root/'game.xapk';apk=root/'game.apk';original_library=b'::'.join(k+b'\0' for k in PATCHES)
            with zipfile.ZipFile(apk,'w') as a:
                a.writestr('lib/armeabi-v7a/libpdandroid.so',original_library)
                a.writestr('assets/origmanifest.xml',b'<manifest/>')
                a.writestr('META-INF/CERT.SF',b'original signing metadata')
            with zipfile.ZipFile(xapk,'w') as z:
                z.write(apk,'com.playdemic.villagelife.android.apk')
                z.writestr('main.241.com.playdemic.villagelife.android.obb',b'TCF1-synthetic')
            out=root/'local';raw,expansion=unpack_game(xapk,out)
            self.assertEqual(expansion.read_bytes(),b'TCF1-synthetic')
            unsigned=make_unsigned(raw,out,gem_screen_inert=False,
                                   local_gem_purchases=False)
            with zipfile.ZipFile(unsigned) as z:
                self.assertNotIn('META-INF/CERT.SF',z.namelist())
                self.assertEqual(z.read('lib/armeabi-v7a/libpdandroid.so'),
                                 patch_library(original_library,gem_screen_inert=False,
                                               local_gem_purchases=False))
            with zipfile.ZipFile(raw) as z:
                self.assertEqual(z.read('lib/armeabi-v7a/libpdandroid.so'),original_library)
