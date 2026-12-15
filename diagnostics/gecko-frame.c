// SPDX-License-Identifier: MIT
// Linux DRM/KMS read-only scanout inspector for the 640x480 GA36 A33.
// No modesets, register writes, network access, mount operations or output files.
#define _FILE_OFFSET_BITS 64
#define _DEFAULT_SOURCE
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>
#include <drm.h>
#include <drm_fourcc.h>
#define W 640u
#define H 480u
#define PTR(p) ((uint64_t)(uintptr_t)(p))
#define CALL(fd,op,p) do { if (ioctl(fd,DRM_IOCTL_##op,p)<0) {perror(#op);return 1;} } while(0)
static int bytespp(uint32_t f){
 switch(f){
 case DRM_FORMAT_RGB565: return 2;
 case DRM_FORMAT_XRGB8888: case DRM_FORMAT_ARGB8888:
 case DRM_FORMAT_XBGR8888: case DRM_FORMAT_ABGR8888: return 4;
 default:return 0;
 }
}
static int render(const unsigned char *base,unsigned pitch,uint32_t fmt){
 unsigned bpp=bytespp(fmt), sums[24][80]={{0}},lo=255,hi=0;
 const char levels[]=" .:-=+*#%@";
 if (!bpp || pitch<W*bpp) return -1;
 for(unsigned y=0;y<H;y++){
  for(unsigned x=0;x<W;x++){
   const unsigned char *p=base+y*pitch+x*bpp;
   unsigned r,g,b;
   if(bpp==2){
    unsigned v=p[0]+256u*p[1];
    r=(v>>11)*255/31;g=((v>>5)&63)*255/63;b=(v&31)*255/31;
   }else{
    int rev=fmt==DRM_FORMAT_XBGR8888||fmt==DRM_FORMAT_ABGR8888;
    r=p[rev?0:2];g=p[1];b=p[rev?2:0];
   }
   unsigned l=(77*r+150*g+29*b)>>8;
   if(l<lo)lo=l;
   if(l>hi)hi=l;
   sums[y/20][x/8]+=l;
  }
 }
 printf("Luma min=%u max=%u (0..255)\n",lo,hi);
 for(unsigned j=0;j<24;j++){
  for(unsigned i=0;i<80;i++){
   unsigned index=(sums[j][i]-lo*160)*9/(160*(hi>lo?hi-lo:1));
   putchar(levels[index]);
  }
  putchar('\n');
 }
 return (int)(hi-lo);
}
static int inspect(int fd){
 uint32_t conn[16]={0};
 struct drm_mode_card_res res={.connector_id_ptr=PTR(conn),.count_connectors=16};
 CALL(fd,MODE_GETRESOURCES,&res);
 if(res.count_connectors>16 || !res.count_connectors){puts("No usable connectors");return 1;}
 for(unsigned i=0;i<res.count_connectors;i++){
  struct drm_mode_modeinfo mode={0};
  struct drm_mode_get_connector c={.connector_id=conn[i],.count_modes=1,.modes_ptr=PTR(&mode)};
  CALL(fd,MODE_GETCONNECTOR,&c);
  if(c.connector_type!=DRM_MODE_CONNECTOR_DSI)continue;
  printf("DSI-%u id=%u connection=%u encoder=%u\n",c.connector_type_id,c.connector_id,c.connection,c.encoder_id);
  if(!c.encoder_id){puts("No encoder");return 1;}
  struct drm_mode_get_encoder e={.encoder_id=c.encoder_id};
  CALL(fd,MODE_GETENCODER,&e);
  if(!e.crtc_id){puts("No active CRTC");return 1;}
  struct drm_mode_crtc cr={.crtc_id=e.crtc_id};
  CALL(fd,MODE_GETCRTC,&cr);
  printf("CRTC=%u valid=%u fb=%u pos=%u,%u mode=%ux%u totals=%ux%u clock=%u kHz\n",cr.crtc_id,cr.mode_valid,cr.fb_id,cr.x,cr.y,cr.mode.hdisplay,cr.mode.vdisplay,cr.mode.htotal,cr.mode.vtotal,cr.mode.clock);
  struct drm_crtc_get_sequence a={.crtc_id=e.crtc_id},b=a;
  if(ioctl(fd,DRM_IOCTL_CRTC_GET_SEQUENCE,&a)==0){
   sleep(1);
   if(ioctl(fd,DRM_IOCTL_CRTC_GET_SEQUENCE,&b)==0){
    printf("CRTC active=%u seq=%llu -> %llu",b.active,(unsigned long long)a.sequence,(unsigned long long)b.sequence);
    if(b.sequence_ns>a.sequence_ns && b.sequence>=a.sequence)
     printf(" vblank=%.2f Hz",(b.sequence-a.sequence)*1e9/(b.sequence_ns-a.sequence_ns));
    puts("");
   }else perror("sequence2");
  }else perror("sequence1");
  CALL(fd,MODE_GETCRTC,&cr);
  if(!cr.mode_valid || !cr.fb_id || cr.x || cr.y || cr.mode.hdisplay!=W || cr.mode.vdisplay!=H){puts("Inactive or nonstandard mode, skipping capture");return 1;}
  struct drm_mode_fb_cmd2 f={.fb_id=cr.fb_id};
  CALL(fd,MODE_GETFB2,&f);
  printf("FB=%u %ux%u format=%.4s pitch=%u offset=%u modifier=0x%llx\n",f.fb_id,f.width,f.height,(char*)&f.pixel_format,f.pitches[0],f.offsets[0],(unsigned long long)f.modifier[0]);
  unsigned bpp=bytespp(f.pixel_format);
  if(!f.handles[0]){puts("No GEM handle; run from the console as root");return 1;}
  if(f.width!=W || f.height!=H || !bpp || f.modifier[0] || f.pitches[0]<W*bpp || f.pitches[0]>16384 || f.offsets[0]>16777216){puts("Unsupported layout, skipping capture");return 1;}
  struct drm_mode_map_dumb m={.handle=f.handles[0]};
  CALL(fd,MODE_MAP_DUMB,&m);
  size_t n=f.offsets[0]+f.pitches[0]*(H-1)+W*bpp;
  unsigned char *p=mmap(NULL,n,PROT_READ,MAP_SHARED,fd,m.offset);
  if(p==MAP_FAILED){perror("read-only mmap");return 1;}
  render(p+f.offsets[0],f.pitches[0],f.pixel_format);
  munmap(p,n);
  return 0;
 }
 puts("No DSI connector");return 1;
}
static int test(void){
 static unsigned char p[H][W*4+32];
 for(unsigned y=0;y<H;y++)memset(p[y],255,W*2);
 if(render(&p[0][0],sizeof p[0],DRM_FORMAT_XRGB8888)!=255)return 1;
 if(render(&p[0][0],sizeof p[0],DRM_FORMAT_RGB565)!=0)return 1;
 if(render(&p[0][0],2,DRM_FORMAT_XRGB8888)!=-1)return 1;
 if(bytespp(0)!=0)return 1;
 puts("PASS");return 0;
}
int main(int argc,char **argv){
 if(argc==2 && !strcmp(argv[1],"--test"))return test();
 setbuf(stdout,NULL);
 puts("Gecko R2 / scanout 1");
 for(int i=0;i<8;i++){
  char path[80];
  snprintf(path,sizeof path,"/sys/class/drm/card%d-DSI-1/status",i);
  if(access(path,F_OK))continue;
  snprintf(path,sizeof path,"/dev/dri/card%d",i);
  puts(path);
  int fd=open(path,O_RDWR|O_CLOEXEC);
  if(fd<0){perror(path);return 1;}
  int rc=inspect(fd);close(fd);return rc;
 }
 puts("No card with DSI-1 found");return 1;
}
