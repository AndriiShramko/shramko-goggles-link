"""Synthetic H.264 parameter sets and slice headers for the phone-source tests (#287, review 39 F2).

The gate in phone_source.py is closed by default: an SPS it cannot read stops the stream. The old
synthetic SPS of these tests (`67 42 00 1f`, 3 bytes of RBSP) could not be read and only passed
because the gate used to let unreadable SPSs through. These helpers write complete, valid headers
bit by bit (H.264 7.3.2.1.1, 7.3.2.2, 7.3.3), so a test says exactly what the stream declares.
"""

SC = b'\x00\x00\x00\x01'


class BitWriter:
    """Writes u(n), ue(v) and se(v) fields, then the RBSP trailing bits."""

    def __init__(self):
        self.bits = []

    def u(self, n, v):
        self.bits += [(v >> (n - 1 - i)) & 1 for i in range(n)]

    def ue(self, v):
        v += 1
        n = v.bit_length()
        self.bits += [0] * (n - 1)
        self.u(n, v)

    def se(self, v):
        self.ue(2 * v - 1 if v > 0 else -2 * v)

    def rbsp(self):
        bits = self.bits + [1]
        bits += [0] * (-len(bits) % 8)
        return bytes(int(''.join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8))


def _escape(rbsp):
    """Insert the emulation-prevention bytes (00 00 0x -> 00 00 03 0x, H.264 7.4.1)."""
    out = bytearray()
    zeros = 0
    for byte in rbsp:
        if zeros >= 2 and byte <= 3:
            out.append(3)
            zeros = 0
        out.append(byte)
        zeros = zeros + 1 if byte == 0 else 0
    return bytes(out)


def nal(nal_type, rbsp, ref_idc=3):
    return SC + bytes([(ref_idc << 5) | nal_type]) + _escape(rbsp)


def sps(width=1920, height=1080, profile=66, sps_id=0, max_ref=1, scaling=False, fps=None):
    """A complete SPS NAL: the size (cropped from whole macroblocks), the profile, max_num_ref_frames,
    the High-profile scaling matrix (flat 16s, all 8 lists) and the VUI timing when given."""
    b = BitWriter()
    w_mbs, h_mbs = -(-width // 16), -(-height // 16)
    crop_r, crop_b = (w_mbs * 16 - width) // 2, (h_mbs * 16 - height) // 2
    b.u(8, profile)
    b.u(8, 0)                      # constraint flags
    b.u(8, 40)                     # level 4.0
    b.ue(sps_id)
    if profile == 100:
        b.ue(1)                    # chroma_format_idc 4:2:0
        b.ue(0)
        b.ue(0)
        b.u(1, 0)
        b.u(1, 1 if scaling else 0)
        if scaling:
            for i in range(8):
                b.u(1, 1)          # seq_scaling_list_present_flag
                b.se(8)            # 8 -> 16, then 16 for the rest of the list
                for _ in range((16 if i < 6 else 64) - 1):
                    b.se(0)
    b.ue(0)                        # log2_max_frame_num_minus4
    b.ue(2)                        # pic_order_cnt_type 2
    b.ue(max_ref)
    b.u(1, 0)                      # gaps_in_frame_num_value_allowed_flag
    b.ue(w_mbs - 1)
    b.ue(h_mbs - 1)
    b.u(1, 1)                      # frame_mbs_only_flag
    b.u(1, 1)                      # direct_8x8_inference_flag
    if crop_r or crop_b:
        b.u(1, 1)
        b.ue(0)
        b.ue(crop_r)
        b.ue(0)
        b.ue(crop_b)
    else:
        b.u(1, 0)
    if fps:
        b.u(1, 1)                  # vui_parameters_present_flag
        b.u(1, 0)                  # aspect_ratio_info_present_flag
        b.u(1, 0)                  # overscan_info_present_flag
        b.u(1, 0)                  # video_signal_type_present_flag
        b.u(1, 0)                  # chroma_loc_info_present_flag
        b.u(1, 1)                  # timing_info_present_flag
        b.u(32, 1)
        b.u(32, 2 * fps)
        b.u(1, 1)
        b.u(4, 0)                  # nal_hrd, vcl_hrd, pic_struct, bitstream_restriction
    else:
        b.u(1, 0)
    return nal(7, b.rbsp())


def pps(pps_id=0, sps_id=0, active_minus1=0):
    """A complete PPS NAL: its id, the SPS it refers to and num_ref_idx_l0_default_active_minus1."""
    b = BitWriter()
    b.ue(pps_id)
    b.ue(sps_id)
    b.u(1, 0)                      # entropy_coding_mode_flag (CAVLC)
    b.u(1, 0)                      # bottom_field_pic_order_in_frame_present_flag
    b.ue(0)                        # num_slice_groups_minus1
    b.ue(active_minus1)
    b.ue(0)                        # num_ref_idx_l1_default_active_minus1
    b.u(1, 0)                      # weighted_pred_flag
    b.u(2, 0)                      # weighted_bipred_idc
    b.se(0)                        # pic_init_qp_minus26
    b.se(0)                        # pic_init_qs_minus26
    b.se(0)                        # chroma_qp_index_offset
    b.u(1, 1)                      # deblocking_filter_control_present_flag
    b.u(1, 0)                      # constrained_intra_pred_flag
    b.u(1, 0)                      # redundant_pic_cnt_present_flag
    return nal(8, b.rbsp())


def slice_nal(idr, slice_type=7, pps_id=0):
    """The start of a slice NAL: first_mb_in_slice 0, slice_type, pic_parameter_set_id."""
    b = BitWriter()
    b.ue(0)
    b.ue(slice_type)
    b.ue(pps_id)
    b.u(8, 0x84)                   # some slice data, so the NAL is not just a header
    return nal(5 if idr else 1, b.rbsp(), ref_idc=3 if idr else 2)


AUD = SC + b'\x09\xf0'             # NAL 9, access unit delimiter
SPS = sps()                        # Baseline 1920x1080, one reference frame, id 0
PPS = SC + b'\x68\xce\x38\x80'     # NAL 8: PPS 0 on SPS 0, one active reference picture
IDR = SC + b'\x65\x88\x84\x00\x10'      # NAL 5, IDR slice: I, PPS 0
NON_IDR = SC + b'\x41\x88\x84\x00\x10'  # NAL 1, non-IDR slice: I, PPS 0
TRUNCATED_SPS = SC + b'\x67\x42\x00\x1f'  # the old 3-byte SPS: profile and level, nothing more
