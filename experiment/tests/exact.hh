static big get80(const auto &bus,int r){
    unsigned char b[16]{};
    memcpy(b,((const unsigned char*)&bus[0])+10*r,10);
    ubig v=0;
    memcpy(&v,b,16);
    return big(v)-(big((v>>79)&1)<<80);
}
// All finite decoded weights are integer multiples of 2^-27. With a finite
// half scale and integer code values the bundled FP32 reference is exact.
static big reference(int fmt,const uint8_t *bytes,const int16_t *a,int width,bool &bad){
    int block=fmt==2?256:32, stride=fmt==2?66:fmt==1?34:18;
    big result=0;
    for(int j=0;j<width;j+=block,bytes+=stride){
        float w[256];
        if((bytes[1]&0x7c)==0x7c){bad=true;continue;}
        if(fmt==2){block_iq2_xxs b;memcpy(&b,bytes,66);dequantize_row_iq2_xxs(&b,w,256);}
        else if(fmt==1){block_q8_0 b;memcpy(&b,bytes,34);dequantize_row_q8_0(&b,w,32);}
        else {block_q4_0 b;memcpy(&b,bytes,18);dequantize_row_q4_0(&b,w,32);}
        for(int k=0;k<block;k++)
            result+=big(int64_t(w[k]*134217728.0f))*int64_t(a[j+k]);
    }
    return result;
}
